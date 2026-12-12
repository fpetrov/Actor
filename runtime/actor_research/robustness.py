"""Follow-up study with fresh maps, independent fits and a coordinated opponent."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from statistics import fmean
import sys
import time
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
import torch

from actor_autonomy import learning, neural, port
from . import artifacts, competition, racing, relay, stats


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    study: Literal["relay.robust.v1"]
    train_starts: list[int] = Field(min_length=2, max_length=5)
    test_starts: list[int] = Field(min_length=2, max_length=5)
    train_size: int = Field(ge=2, le=500)
    test_size: int = Field(ge=2, le=256)
    draws: int = Field(ge=100, le=4000)

    @model_validator(mode="after")
    def disjoint(self) -> Self:
        if len(self.train_starts) != len(self.test_starts):
            raise ValueError("Each fit requires a fresh test block")
        seen = set()
        for starts, size in ((self.train_starts, self.train_size), (self.test_starts, self.test_size)):
            for start in starts:
                rows = competition.Block(start=start, count=size).seeds
                if seen.intersection(rows):
                    raise ValueError("Overlapping maps")
                seen.update(rows)
        return self


def features(f):
    x = f.facts
    a = x.get("partner.reserved")
    return (float(x["role"] == "oil"), x["seat"], x["ticks_left"] / 32,
            x["need.oil"] / 4, x["need.bread"] / 4, x["cost.oil"] / 4, x["cost.bread"] / 4,
            x.get("partner.cost.oil", 0) / 4, x.get("partner.cost.bread", 0) / 4,
            float(a == "oil"), float(a == "bread"))


def corpus(seeds):
    rows = []
    for seed in seeds:
        actors = tuple(racing.exploratory(relay.draw(seed, 30, i)) for i in range(4))
        match = relay.Relay(relay.Map(seed), coordination=(True, False)).play(actors)
        for moves in racing.seats(match):
            decisions = [t.before for t in moves if t.action in relay.CONTRACTS]
            goals = [s for s in racing.samples(moves) if s.action in relay.CONTRACTS]
            for i, (f, s) in enumerate(zip(decisions, goals, strict=True)):
                label = learning.Demonstration(s.key, s.legal, racing.bid(f), "rule_teacher")
                after = features(decisions[i + 1]) if s.status == "continue" else None
                rows.append(neural.Example(features(f), s, after, label))
    return rows


def filter_with(prior):
    def factory(seed, calls):
        policy = racing.AdaptiveRoute()
        policy.prior = list(prior)
        return policy
    return factory


REGIMES = ("normal", "reversed", "calm")
NEURAL = {
    "clone_mlp": {"clone_steps": 160},
    "fqi_mlp": {"rounds": 6, "steps": 25},
    "fine_tuned": {"clone_steps": 80, "rounds": 6, "steps": 25, "prior_weight": .2},
}
CONTRASTS = [
    ("balanced", "bids"), ("stable", "bids"), ("balanced", "filter"),
    ("clone_mlp", "imitation"), ("fqi_mlp", "options"), ("fine_tuned", "fqi_mlp"),
    ("fine_tuned", "clone_mlp"), ("fine_tuned", "bids"),
]


def plans(seeds):
    cloning, _, options, _ = racing.learn_offline(seeds)
    fixed = competition.fixed
    arm = competition.Arm
    arms = [
        arm("weather", fixed(racing.weather)), arm("bids", fixed(racing.bid)),
        arm("filter", filter_with((1/3, 1/3, 1/3))), arm("balanced", filter_with((.65, .25, .1))),
        arm("stable", filter_with((.9, .05, .05))),
        arm("imitation", fixed(racing.imitation_policy(cloning))), arm("options", fixed(options.policy())),
    ]
    rows = corpus(seeds)
    fits, weights = {}, {}
    for name, args in NEURAL.items():
        model = neural.NeuralPolicy(len(rows[0].features), relay.CONTRACTS, seed=seeds.start)
        fits[name] = model.fit(rows, credit=options.high.credit, **args)
        weights[name] = model.export()
        # Cache one immutable table per fit. Keys contain only features visible
        # to this courier. Verify the actual exported checkpoint at inference.
        choose = lru_cache(maxsize=4096)(neural.NeuralPolicy.restore(weights[name]).choose)

        def high(f, evaluate=choose):
            return evaluate(features(f), f.legal) or racing.greedy(f)

        arms.append(arm(name, fixed(options.policy(strategic=high))))
    return arms, fits, weights


def execute(config, output):
    cfg = Config.model_validate(config)
    run = artifacts.Run(output, cfg.model_dump())
    groups = {regime: defaultdict(list) for regime in REGIMES}
    report = {"study": cfg.study, "config_sha256": run.config, "opponent": "bids",
              "torch": str(torch.__version__), "algorithms": NEURAL, "folds": [], "conditions": {}}
    costs = []
    with (run.path / "matches.jsonl").open("x") as f:
        for start, held in zip(cfg.train_starts, cfg.test_starts, strict=True):
            t0 = time.perf_counter()
            arms, fits, weights = plans(range(start, start + cfg.train_size))
            t1 = time.perf_counter()
            artifacts.save(run.path / f"nets-{start}.json", weights)
            fold = {"train_start": start, "test_start": held, "fits": fits, "points": {}}
            for condition in REGIMES:
                by_policy = {}
                for arm in arms:
                    points = []
                    for seed in range(held, held + cfg.test_size):
                        row = competition.match(seed, 0, condition, arm, "bid")
                        f.write(artifacts.canonical({"fit": start, **row}) + "\n")
                        groups[condition][arm.name].append(row)
                        points.append(row["points"])
                    by_policy[arm.name] = fmean(points)
                fold["points"][condition] = by_policy
            report["folds"].append(fold)
            costs.append({"train_s": t1 - t0, "evaluate_s": time.perf_counter() - t1})
            print(f"Fit {start}   {cfg.test_size * len(arms) * len(REGIMES)} held-out races", flush=True)
    for condition, data in groups.items():
        results, scores = competition.summarize(data)
        contrasts = {f"{a}-{b}": stats.paired(scores[a], scores[b], draws=cfg.draws)
                     for a, b in CONTRASTS}
        report["conditions"][condition] = {"arms": results, "contrasts": contrasts}
    report = stats.rounded(report)
    run.finish(report, [sys.modules[__name__], relay, racing, learning, neural, port, stats, artifacts, competition],
               timing=stats.rounded(costs))
    return report
