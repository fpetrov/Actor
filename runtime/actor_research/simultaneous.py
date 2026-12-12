"""Paired scheduling experiment in a real two-player simultaneous game."""
from __future__ import annotations

import asyncio
from importlib.metadata import version
import math
import random
import statistics
import sys
import time
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

import actor_pettingzoo as pz
from actor_autonomy import director, jobs, port, recipes, stream
from . import artifacts, stats

# Delays are cancellable simulated I/O, in milliseconds. "director" uses
# the same private chooser but wraps each move in a real single-step job.
CASES = {"director": (0, 0), "direct": (0, 0), "both": (5, 5),
         "slow_first": (9, 1), "slow_second": (1, 9)}
APIS = ("aec", "parallel")
OWNERS = ("player_0", "player_1")


class Config(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    study: Literal["simultaneous.v1"]
    seed: int = Field(ge=1, le=2**31)
    pairs: int = Field(ge=2, le=64, multiple_of=2)
    rounds: int = Field(ge=2, le=64)

    @model_validator(mode="after")
    def budget(self) -> Self:
        if self.pairs * self.rounds > 1024:
            raise ValueError("Study exceeds its paired round budget")
        return self


def schedule(cfg):
    conditions = list(CASES)
    for i in range(cfg.pairs):
        pos = i % len(conditions)
        for case in conditions[pos:] + conditions[:pos]:
            # For each condition, alternate which API runs first by seed.
            order = APIS if (i + conditions.index(case)) % 2 == 0 else APIS[::-1]
            yield cfg.seed + i, case, order


def choose(rng, other):
    if other == 3 or rng.randrange(2) == 0:
        return rng.randrange(3)
    return (other + 1) % 3


def reference(seed, rounds):
    """Independent step and reward calculation for the three-gesture game."""
    randoms = [random.Random(2 * seed + i) for i in range(2)]
    last = (3, 3)
    scores = [0, 0]
    trace = []
    for _ in range(rounds):
        pair = tuple(choose(rng, last[1 - i]) for i, rng in enumerate(randoms))
        reward = (0, 1, -1)[(pair[0] - pair[1]) % 3]
        scores[0] += reward
        scores[1] -= reward
        trace.append([(last[1 - i], pair[i], reward if i == 0 else -reward, scores[i]) for i in range(2)])
        last = pair
    return trace


def audit(game, expected):
    for i, name in enumerate(OWNERS):
        turns = game.turns(name)
        if len(turns) != len(expected):
            raise ValueError("Missing feedback")
        for j, turn in enumerate(turns):
            before, after = turn.before, turn.after
            previous, action, reward, total = expected[j][i]
            status = "truncated" if j + 1 == len(expected) else "playing"
            if (before.owner != name or after.owner != name or before.status != "playing"
                    or before.facts != {"other": previous, "reward": expected[j - 1][i][2] if j else 0,
                                        "score": total - reward, "turn": True}
                    or before.legal != ("act.0", "act.1", "act.2")
                    or turn.operation.name != f"act.{action}" or turn.reward != reward
                    or after.facts["reward"] != reward or after.facts["score"] != total
                    or after.status != status or after.outcome is not None
                    or j and turns[j - 1].after != before):
                raise ValueError("Unexpected private observation, action or reward")


class Player:
    def __init__(self, seed, delay):
        self.rng = random.Random(seed)
        self.delay = delay
        self.intervals = []

    def select(self, frame):
        return f"act.{choose(self.rng, frame.facts['other'])}"

    async def request(self, frame):
        start = time.perf_counter()
        if self.delay:
            await asyncio.sleep(self.delay / 1000)
        value = self.select(frame)
        self.intervals.append((start, time.perf_counter()))
        return value


async def measure(rps, api, case, seed, expected):
    cls, make = (pz.Match, rps.env) if api == "aec" else (pz.ParallelMatch, rps.parallel_env)
    players = {k: Player(2 * seed + i, CASES[case][i]) for i, k in enumerate(OWNERS)}
    with cls(make(max_cycles=len(expected)), "study", seed=seed,
             project=lambda _, obs: {"other": int(obs)}, outcome=lambda *_: "unexpected") as game:
        if game.owners != OWNERS:
            raise ValueError("Unexpected roster")
        start = time.perf_counter()
        if case == "director":
            result = await game.run(lambda k, seat: pz.controller(seat, players[k].select), seconds=5.)
        else:
            await game.play_async({k: p.request for k, p in players.items()}, seconds=5.)
        elapsed = time.perf_counter() - start
        audit(game, expected)
    measurement = {"wall_ms": elapsed * 1000}
    if case == "director":
        measurement["confirmed_jobs"] = sum(r.confirmed for r in result.values())
    else:
        spans = list(zip(*(p.intervals for p in players.values()), strict=True))
        if len(spans) != len(expected):
            raise ValueError("One policy invocation per decision is required")
        measurement["overlap_ms"] = 1000 * sum(max(0., min(b, d) - max(a, c)) for (a, b), (c, d) in spans)
    return measurement


def summarize(cfg, samples):
    """Bootstrap whole paired games. Individual rounds share a trajectory."""
    if ([(r["seed"], r["case"], r["first"]) for r in samples]
            != [(s, c, order[0]) for s, c, order in schedule(cfg)]):
        raise ValueError("Incomplete or reordered crossover schedule")
    for r in samples:
        for api in APIS:
            row = r[api]
            wall = row["wall_ms"]
            if not math.isfinite(wall) or not wall > 0:
                raise ValueError("Invalid wall time")
            if r["case"] == "director":
                if type(row["confirmed_jobs"]) is not int or not 0 <= row["confirmed_jobs"] <= 2 * cfg.rounds:
                    raise ValueError("Invalid job count")
            elif not 0 <= row["overlap_ms"] <= (wall if api == "parallel" else 0):
                raise ValueError("Impossible policy overlap")
    result = {}
    for name in CASES:
        rows = [r for r in samples if r["case"] == name]
        times = [{r["seed"]: r[api]["wall_ms"] for r in rows} for api in APIS]
        ratios = [a / b for a, b in zip(times[0].values(), times[1].values(), strict=True)]
        result[name] = {
            "median_ms": {api: statistics.median(values.values()) for api, values in zip(APIS, times)},
            "median_aec_over_parallel": statistics.median(ratios),
            "saved_ms": stats.paired(*times),
        }
        for metric in ("overlap_ms", "confirmed_jobs"):
            if metric in rows[0]["aec"]:
                result[name]["median_" + metric] = {
                    api: statistics.median(r[api][metric] for r in rows) for api in APIS}
    return result


def report(cfg, versions):
    games = cfg.pairs * len(CASES) * 2
    traces = [reference(s, cfg.rounds) for s in range(cfg.seed, cfg.seed + cfg.pairs)]
    return {"study": cfg.study, "config_sha256": artifacts.digest(cfg.model_dump()), "versions": versions,
            "delays_ms": CASES, "games": games, "warmups": 4,
            "decisions": 2 * cfg.rounds * games, "truncated_games": games,
            "matched_api_pairs": games // 2, "distinct_traces": len({artifacts.digest(t) for t in traces}),
            "traces_sha256": artifacts.digest(traces)}


def verify(folder):
    """Recompute the schedule, independent game reference and summary without PettingZoo."""
    artifacts.verify(folder)
    cfg = Config.model_validate(artifacts.read_json(folder / "config.json"))
    data = artifacts.read_json(folder / "report.json")
    profile = artifacts.read_json(folder / "profile.json")
    if (data != stats.rounded(report(cfg, data["versions"]))
            or profile["summary"] != stats.rounded(summarize(cfg, profile["samples"]))):
        raise ValueError("Study report does not match reference or timings")


async def execute(config, output):
    cfg = Config.model_validate(config)
    try:
        from pettingzoo.classic import rps_v2
        from pettingzoo.classic.rps import rps
        from pettingzoo.utils import conversions
    except ImportError as error:
        raise RuntimeError("Install runtime[pettingzoo] to run this study") from error
    run = artifacts.Run(output, cfg.model_dump())
    versions = {k: version(k) for k in ("pettingzoo", "gymnasium", "numpy", "pygame-ce", "pydantic")}
    for api in APIS:
        for case in ("direct", "director"):
            await measure(rps_v2, api, case, cfg.seed - 1, reference(cfg.seed - 1, cfg.rounds))
    samples = []
    for seed, case, order in schedule(cfg):
        expected = reference(seed, cfg.rounds)
        row = {"seed": seed, "case": case, "first": order[0]}
        for api in order:
            row[api] = await measure(rps_v2, api, case, seed, expected)
        samples.append(row)
    score = stats.rounded(report(cfg, versions))
    samples = stats.rounded(samples)
    profile = {"summary": stats.rounded(summarize(cfg, samples)), "samples": samples}
    run.finish(score, [sys.modules[__name__], artifacts, stats, director, jobs, port, recipes, stream,
                       pz, rps, conversions], timing=profile)
    verify(run.path)
    return score
