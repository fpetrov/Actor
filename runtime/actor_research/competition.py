"""Train on Relay, freeze every policy, compare on untouched paired maps."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import fmean
import sys
import time
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from actor_autonomy import learning, port
from . import artifacts, racing, relay, stats


class Block(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    start: int = Field(ge=0, le=2**52)
    count: int = Field(ge=1, le=5000)

    @property
    def seeds(self):
        return range(self.start, self.start + self.count)


class Config(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    study: Literal["relay.v1"]
    train: Block
    validation: Block
    test: Block
    checkpoints: list[int] = Field(min_length=1, max_length=8)
    conditions: list[Literal["normal", "reversed", "calm"]] = Field(min_length=1, max_length=3)
    draws: int = Field(ge=100, le=10000, default=2000)
    opponent: Literal["weather", "bid"] = "weather"

    @model_validator(mode="after")
    def valid(self) -> Self:
        a, b, c = map(lambda x: set(x.seeds), (self.train, self.validation, self.test))
        if a & b or b & c or a & c:
            raise ValueError("Training, validation and evaluation maps must be disjoint")
        if (self.checkpoints != sorted(set(self.checkpoints)) or self.checkpoints[0] < 1
                or self.checkpoints[-1] != self.train.count):
            raise ValueError("Set increasing checkpoints including the final training step")
        if len(set(self.conditions)) != len(self.conditions):
            raise ValueError("Duplicate condition")
        if (self.validation.count * len(self.checkpoints) > 4096
                or self.test.count * len(self.conditions) > 2048
                or self.test.count * self.draws > 4_000_000):
            raise ValueError("Experiment exceeds the local study budget")
        return self


@dataclass
class Arm:
    name: str
    factory: object
    bids: bool = True


def fixed(policy):
    return lambda seed, stats: policy


def train(cfg, run):
    costs = {}
    curve, interactions = {}, {}
    t0 = time.perf_counter()
    cloning, flat, opt, interactions["offline"] = racing.learn_offline(cfg.train.seeds)
    costs["offline_s"] = time.perf_counter() - t0
    checkpoints = {"imitation": cloning.export(), "flat": flat.export(), "options": opt.export()}

    def learned(model, strategy=None):
        return lambda seed, stats: model.policy(seed=seed, strategic=strategy, stats=stats)

    arms = [
        Arm("random", lambda seed, stats: racing.random_policy(seed)),
        Arm("shortest", fixed(racing.greedy)), Arm("weather", fixed(racing.weather)),
        Arm("independent", fixed(racing.bid), False), Arm("bids", fixed(racing.bid)),
        Arm("filter", lambda seed, stats: racing.AdaptiveRoute()),
        Arm("imitation", fixed(racing.imitation_policy(cloning))),
        Arm("flat", learned(flat)), Arm("options", learned(opt)),
        Arm("options_solo", learned(opt), False),
        Arm("bids_options", learned(opt, racing.bid)),
        Arm("bad_plan", learned(opt, racing.strategic_error)),
    ]
    for name in ("online", "self_play"):
        t0 = time.perf_counter()
        policy, saves, interactions[name] = racing.learn_online(
            cfg.train.seeds, self_play=name == "self_play", checkpoints=cfg.checkpoints)
        costs[name + "_s"] = time.perf_counter() - t0
        arms.append(Arm(name, learned(policy)))
        checkpoints[name] = policy.export()
        curve[name] = []
        for n, snapshot in saves.items():
            arm = Arm(name, learned(snapshot))
            scores = [match(seed, 0, "normal", arm, cfg.opponent)["points"] for seed in cfg.validation.seeds]
            curve[name].append({"matches": n, "validation_points": fmean(scores),
                                "updates": snapshot.high.updates + snapshot.low.updates})
    artifacts.save(run.path / "weights.json", {"spec": "relay.tables.v1", "models": checkpoints})
    return arms, curve, interactions, costs


def match(seed, crew, condition, arm, opponent, *, record=False):
    """Rotate candidate side. Coordinates and private PRNG streams stay paired."""
    level = relay.Map(seed, forecast=condition)
    rival = getattr(racing, opponent) if opponent in ("weather", "bid") else None
    if rival is None:
        raise ValueError("Unregistered opponent")
    with_bids = tuple(arm.bids if side == crew else True for side in (0, 1))
    race = relay.Relay(level, coordination=with_bids)
    calls = Counter()
    policies = tuple(arm.factory(relay.draw(seed, 51, i % 2), calls) if i // 2 == crew else rival
                     for i in range(4))
    race.play(policies)
    x = [race.observe(i).facts for i in range(2 * crew, 2 * crew + 2)]
    decisions = sum(i // 2 == crew for i, _ in race.history)
    row = {
        "seed": seed, "crew": crew, "condition": condition, "policy": arm.name,
        "opponent": opponent, "bids": arm.bids, "ticks": race.tick,
        "points": .5 if race.winner is None else float(race.winner == crew),
        "delivered": race.score(crew), "rival": race.score(1 - crew),
        "wasted": sum(z["wasted"] for z in x), "delay_ticks": sum(z["delays"] for z in x),
        "decisions": decisions, "by_speciality": {z["role"]: z["delivered"] for z in x},
        "learned": calls["learned"], "fallback": calls["fallback"],
    }
    if record:
        row["actions"] = [[t.before.sequence, i, t.action, t.ticks, t.delivered, t.wasted] for i, t in race.history]
    return row


def summarize(rows):
    result = {}
    scores = {}
    for policy, trials in sorted(rows.items()):
        n = len(trials)
        scores[policy] = stats.blocks((r["seed"], r["points"]) for r in trials)
        queried = sum(r["fallback"] + r["learned"] for r in trials)
        wdl = Counter(r["points"] for r in trials)
        result[policy] = {
            "matches": n, "wdl": [wdl[p] for p in (1, .5, 0)],
            **{field: fmean(r[field] for r in trials) for field in
               ("points", "ticks", "delivered", "wasted", "delay_ticks", "decisions")},
            "deliveries_per_100_ticks": 100 * sum(r["delivered"] for r in trials) / sum(r["ticks"] for r in trials),
            "by_speciality": {g: fmean(r["by_speciality"][g] for r in trials) for g in relay.GOODS},
            "learned_coverage": sum(r["learned"] for r in trials) / queried if queried else None,
        }
    return result, scores


# Register contrasts before looking at held-out results. These are descriptive
# paired estimates without multiplicity or training-seed corrections.
CONTRASTS = [
    ("weather", "shortest"), ("bids", "independent"), ("filter", "bids"),
    ("options", "flat"), ("options", "options_solo"), ("options", "imitation"),
    ("bids_options", "options"), ("bids_options", "bad_plan"),
    ("online", "options"), ("self_play", "online"),
]


def execute(config, output):
    cfg = Config.model_validate(config)
    run = artifacts.Run(output, cfg.model_dump())
    arms, curve, interactions, costs = train(cfg, run)
    report = {"study": cfg.study, "config_sha256": run.config, "interactions": interactions,
              "validation": curve, "conditions": {}, "opponent": cfg.opponent}
    with (run.path / "matches.jsonl").open("x") as f:
        for condition in cfg.conditions:
            t0 = time.perf_counter()
            groups = defaultdict(list)
            for seed in cfg.test.seeds:
                for arm in arms:
                    for crew in (0, 1):
                        row = match(seed, crew, condition, arm, cfg.opponent, record=seed == cfg.test.start)
                        f.write(artifacts.canonical(row) + "\n")
                        groups[arm.name].append(row)
            costs[condition + "_s"] = time.perf_counter() - t0
            results, scores = summarize(groups)
            contrasts = {f"{a}-{b}": stats.paired(scores[a], scores[b], draws=cfg.draws)
                         for a, b in CONTRASTS}
            report["conditions"][condition] = {"arms": results, "contrasts": contrasts}
            f.flush()
            print(f"{condition}   {len(arms) * 2 * cfg.test.count} races", flush=True)
    report = stats.rounded(report)
    run.finish(report, [sys.modules[__name__], relay, racing, learning, port, stats, artifacts],
               timing=stats.rounded(costs))
    return report
