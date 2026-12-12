"""Fixed-budget public-game transfer study, using real AEC steps throughout."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from importlib.metadata import version
import json
from pathlib import Path
import random
from statistics import fmean
import sys
import time
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

import actor_pettingzoo as aec
from actor_autonomy import bounds, director, jobs, learning, port, recipes, stream
from . import artifacts, board, stats


ARMS = ("random", "tactic", "raw", "shared", "clone", "rival", "bounded", "mentor", "online", "refit")
OPPONENTS = {"random": board.moves, "tactic": board.tactic, "search": board.best}


class Config(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    study: Literal["duel.v1"]
    train_starts: list[int] = Field(min_length=1, max_length=8)
    checkpoints: list[int] = Field(min_length=1, max_length=6)
    test_start: int = Field(ge=0, le=2**31)
    test_count: int = Field(ge=1, le=512)
    draws: int = Field(ge=100, le=5000)

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        count = self.checkpoints[-1]
        if (self.checkpoints != sorted(set(self.checkpoints)) or self.checkpoints[0] < 1
                or not 2 <= count <= 8192):
            raise ValueError("Use increasing bounded checkpoints")
        used = set(range(self.test_start, self.test_start + self.test_count))
        for start in self.train_starts:
            window = range(start, start + 2 * count)
            if not 0 <= start <= 2**31 or used.intersection(window):
                raise ValueError("Use independent seed ranges")
            used.update(window)
        if (len(self.train_starts) * (2 * count + 60 * self.test_count) > 100_000
                or self.draws * self.test_count > 1_000_000):
            raise ValueError("Study exceeds its CPU budget")
        return self


def table():
    return learning.Values(learning.Credit(gamma=1., tick_cost=0.))


@dataclass(frozen=True)
class Policy:
    model: learning.Values | learning.Imitation
    pooled: bool = True
    guard: bounds.ReplyBounds | None = None

    def __call__(self, state):
        code = board.encode(state, self.pooled)
        options = code.legal
        if self.guard is not None:
            intervals = self.guard.actions(code.key, code.legal)
            floor = max(v.low for v in intervals.values())
            options = tuple(k for k in options if intervals[k].low == floor)
        if isinstance(self.model, learning.Imitation):
            suggestion = self.model.choose(code.key, options)
            if suggestion:
                options = (suggestion,)
        else:
            scores = self.model.scores(code.key, options)
            if scores:
                best = max(scores.values())
                options = tuple(a for a, score in scores.items() if score == best)
        return code.expand(options)


def ordered(game, reports):
    """Join the public transcript only after both private traces have closed."""
    owners = game.owners
    if len(owners) != 2 or any(r.reason != "terminated" for r in reports.values()):
        raise ValueError("A public replay requires both terminal observations")
    turns = sorted((t for k in owners for t in game.turns(k)), key=lambda t: -len(t.before.legal))
    if not 5 <= len(turns) <= 9 or sum(r.confirmed for r in reports.values()) != len(turns):
        raise ValueError("Invalid number of acknowledgements")
    state = board.EMPTY
    for i, t in enumerate(turns):
        if (t.before.owner != owners[i % 2] or t.before.facts["board"] != state
                or t.before.legal != tuple(board.CELLS[x] for x in board.moves(state))
                or t.operation.name not in t.before.legal or board.terminal(state) is not None):
            raise ValueError("Public moves disagree with external observations")
        state = board.next_board(state, board.CELLS.index(t.operation.name))
        if i + 2 < len(turns) and (t.after != turns[i+2].before or t.reward):
            raise ValueError("Broken owner feedback")
    score = board.terminal(state)
    if score is None:
        raise ValueError("Missing board result")
    for t, expected in zip(turns[-2:], (score, -score)):
        if (t.reward != expected or t.after.status != "terminated"
                or reports[t.before.owner].outcome != board.outcome(t.before.owner, expected)):
            raise ValueError("Declared result does not match the terminal board")
    return tuple(turns)


async def play(make, seed, policies, *, epsilon=0.):
    """Separate local RNGs share only the declared public seed."""
    with aec.Match(make(), f"trial.{seed}", seed=seed, project=board.project,
                   outcome=board.outcome, max_steps=9) as game:
        def create(owner, seat):
            rng = random.Random(f"duel.v1/{seed}/{owner}")
            policy = policies[game.owners.index(owner)]

            def choose(frame):
                state = frame.facts["board"]
                literal = board.moves if epsilon and rng.random() < epsilon else policy
                return board.CELLS[rng.choice(literal(state))]

            return aec.controller(seat, choose)

        reports = await game.run(create, seconds=5., limit=9)
        return ordered(game, reports)


def samples(turns, *, pooled=True, rival=True):
    """Build measured outcomes and either same-owner or opposing continuations."""
    codes = [board.encode(t.before.facts["board"], pooled) for t in turns]
    for i, (code, t) in enumerate(zip(codes, turns)):
        choice = code.groups[board.CELLS.index(t.operation.name)]
        fields = (code.key, code.legal, choice, 1, 0.)
        target = i + (1 if rival else 2)
        if target >= len(codes):
            yield learning.Experience(*fields, status="terminated", outcome=t.reward)
        else:
            cls = learning.RivalTurn if rival else learning.Experience
            yield cls(*fields, codes[target].key, codes[target].legal)


def trace(turns):
    first_seat = turns[-1] if len(turns) % 2 else turns[-2]
    return {"moves": "".join(t.operation.name[-1] for t in turns),
            "first": int(first_seat.reward)}


class Learners:
    def __init__(self, start):
        self.raw, self.shared, self.rival, self.selfplay = [], [], [], []
        self.online = table()
        self.clone = learning.Imitation()
        self.teacher = random.Random(f"duel.v1/teacher/{start}")

    def teach(self, turns):
        self.raw.extend(samples(turns, pooled=False, rival=False))
        self.shared.extend(samples(turns, rival=False))
        self.rival.extend(samples(turns))
        for t in turns:
            state = t.before.facts["board"]
            code = board.encode(state)
            label = code.groups[self.teacher.choice(board.tactic(state))]
            self.clone.teach(learning.Demonstration(code.key, code.legal, label, "tactic"))

    def update(self, turns):
        for row in samples(turns):
            self.selfplay.append(row)
            self.online.update(row)

    def fit(self):
        graph = bounds.ReplyBounds(self.rival)
        base = table().fit(self.rival, passes=9)
        policies = {
            "random": board.moves, "tactic": board.tactic,
            "raw": Policy(table().fit(self.raw, passes=9), pooled=False),
            "shared": Policy(table().fit(self.shared, passes=9)),
            "clone": Policy(self.clone), "rival": Policy(base),
            "bounded": Policy(base, guard=graph), "mentor": Policy(self.clone, guard=graph),
            "online": Policy(self.online), "refit": Policy(table().fit(self.selfplay, passes=9)),
        }
        diagnostics = board.verify_bounds(graph)
        diagnostics.update(states=graph.states, edges=graph.observed, random_actions=len(self.raw),
                           self_actions=len(self.selfplay))
        return policies, {"coverage": diagnostics, "exact": {k: board.audit(p) for k, p in policies.items()}}


def describe(results, reference, draws):
    per_seed = stats.blocks((seed, score) for _, seed, _, score in results)
    per_fit = stats.blocks((fit, score) for fit, _, _, score in results)
    outcomes = Counter(row[-1] for row in results)
    return {"games": len(results), "wins": outcomes[1], "losses": outcomes[-1],
            "draws": outcomes[0], "score": fmean(per_seed.values()),
            "by_fit": per_fit,
            "by_seat": stats.blocks((seat, score) for _, _, seat, score in results),
            "vs_rival": stats.paired(per_seed, reference, draws=draws)}


def replay(row, opponent=None, seat=None):
    """Independently rescore a compact journal without loading the training code or simulator."""
    moves = row["moves"]
    if (type(moves) is not str or not 5 <= len(moves) <= 9 or set(moves) - set("012345678")
            or type(row["first"]) is not int):
        raise ValueError("Invalid move record")
    state = board.EMPTY
    for i, label in enumerate(moves):
        if board.terminal(state) is not None:
            raise ValueError("Moves after a final position")
        if opponent and i % 2 != seat and int(label) not in OPPONENTS[opponent](state):
            raise ValueError("Opponent deviated from declared policy")
        state = board.next_board(state, int(label))
    score = board.terminal(state)
    if score is None or row["first"] != (score if len(moves) % 2 == 0 else -score):
        raise ValueError("Recorded result disagrees with played moves")
    return row["first"] if seat != 1 else -row["first"]


def _line(source):
    raw = source.readline(1024)
    if not raw or len(raw) == 1024:
        raise ValueError("Truncated or oversized journal row")
    data = json.loads(raw)
    if artifacts.canonical(data) + "\n" != raw:
        raise ValueError("Non-canonical journal entry")
    return data


def rescore(output, cfg):
    """Require every planned fit, seat, seed and reference exactly once."""
    count = cfg.checkpoints[-1]
    results = defaultdict(lambda: defaultdict(list))
    with (Path(output) / "training.jsonl").open(encoding="utf-8") as training, (Path(output) / "matches.jsonl").open(encoding="utf-8") as games:
        for fit in cfg.train_starts:
            for i in range(count):
                row = _line(training)
                if (row["fit"], row["random_seed"], row["self_seed"]) != (fit, fit+i, fit+count+i):
                    raise ValueError("Unexpected training stream")
                replay(row["random"])
                replay(row["self"])
            for opponent in OPPONENTS:
                for arm in ARMS:
                    for seed in range(cfg.test_start, cfg.test_start + cfg.test_count):
                        for seat in (0, 1):
                            row = _line(games)
                            block = (row["fit"], row["opponent"], row["policy"], row["seed"], row["seat"])
                            if block != (fit, opponent, arm, seed, seat):
                                raise ValueError("Unexpected evaluation block")
                            score = replay(row, opponent, seat)
                            results[opponent][arm].append((fit, seed, seat, score))
        if training.read(1) or games.read(1):
            raise ValueError("Extra records after final block")
    scores = {}
    for opponent, study in results.items():
        reference = stats.blocks((seed, score) for _, seed, _, score in study["rival"])
        scores[opponent] = {name: describe(rows, reference, cfg.draws) for name, rows in study.items()}
    return scores


async def train(cfg, start, make, sink):
    learner = Learners(start)
    count = cfg.checkpoints[-1]
    snapshots = {}
    for i in range(count):
        reference = await play(make, start + i, (board.moves, board.moves))
        learner.teach(reference)
        epsilon = .85 - .70 * i / (count - 1)
        current = Policy(learner.online)
        own = await play(make, start + count + i, (current, current), epsilon=epsilon)
        learner.update(own)
        sink.write(artifacts.canonical({"fit": start, "random_seed": start + i, "random": trace(reference),
                                        "self_seed": start + count + i, "self": trace(own)}) + "\n")
        if i + 1 in cfg.checkpoints:
            policies, snapshots[i+1] = learner.fit()
            print("Fitted", start, i + 1, flush=True)
    return policies, snapshots


async def execute(config, output):
    cfg = Config.model_validate(config)
    try:
        from pettingzoo.classic import tictactoe_v3
        from pettingzoo.classic.tictactoe import tictactoe
    except ImportError as error:
        raise RuntimeError("Install runtime[pettingzoo] for the two optional games") from error
    run = artifacts.Run(output, cfg.model_dump())
    start = time.perf_counter()
    versions = {k: version(k) for k in ("pettingzoo", "gymnasium", "pygame-ce", "numpy", "pydantic")}
    snapshots = {}
    make = tictactoe_v3.env
    with run.records("training.jsonl") as training, run.records("matches.jsonl") as games:
        for fit in cfg.train_starts:
            policies, snapshots[fit] = await train(cfg, fit, make, training)
            for opponent, strategy in OPPONENTS.items():
                for name, policy in policies.items():
                    for seed in range(cfg.test_start, cfg.test_start + cfg.test_count):
                        for seat in (0, 1):
                            pair = (policy, strategy) if seat == 0 else (strategy, policy)
                            row = trace(await play(make, seed, pair))
                            games.write(artifacts.canonical(dict(row, seed=seed, fit=fit, seat=seat,
                                                                opponent=opponent, policy=name)) + "\n")
                print("Tested", fit, opponent, flush=True)
    scores = rescore(run.path, cfg)
    total = len(cfg.train_starts) * (2 * cfg.checkpoints[-1] + 60 * cfg.test_count)
    report = {"study": cfg.study, "versions": versions, "config_sha256": run.config, "games": total,
              "held_out": scores, "training": snapshots}
    elapsed = time.perf_counter() - start
    run.finish(stats.rounded(report), [sys.modules[__name__], tictactoe, aec, board, director, learning, jobs,
                                      bounds, port, recipes, stream, stats, artifacts],
               timing={"seconds": elapsed, "games_per_s_including_fit_and_audit": total / elapsed})
    return report
