"""First arrivals under inconsistent observations and unreliable helpers."""
from __future__ import annotations

import random
import sys
import time

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from actor_autonomy import allocation
from actor_vigil import triage
from . import artifacts as files, stats

ARMS = ("nearest", "greedy", "total", "latest")
VIEWS = ("complete", "partial", "hidden", "unreliable")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)
    study: Literal["vigil.allocation.v1"]
    start: int = Field(ge=0, le=2**31-1)
    count: int = Field(ge=2, le=2048)
    span: int = Field(ge=1, le=2048)
    radius: int = Field(ge=1, le=2048)
    coverage: float = Field(ge=0, le=1)
    inactive: float = Field(ge=0, le=1)


def scene(cfg, seed):
    rng = random.Random(seed)
    def point(index):
        return triage.Point(index, rng.randrange(cfg.span), rng.randrange(cfg.span))
    workers = tuple(point(i+1) for i in range(rng.randint(2, 7)))
    patients = tuple(point(i+10) for i in range(rng.randint(1, 6)))
    signals = frozenset(w.ref for w in workers if rng.random() < cfg.coverage)
    active = tuple(w for w in workers if w == workers[0] or rng.random() >= cfg.inactive)
    return workers, patients, signals, active


def project(me, visible, patients, radius):
    """The observer sees only other helpers who signalled and are within range."""
    return (tuple(w for w in visible if w != me and me.distance(w) <= radius),
            tuple(p for p in patients if me.distance(p) <= radius))


def compare(cfg, seed, timing):
    everyone, patients, signals, active = scene(cfg, seed)
    tasks = {p.ref: p for p in patients}
    result = {}
    for view in VIEWS:
        radius = cfg.span * 2 if view == "complete" else cfg.radius
        available = active if view == "unreliable" else everyone
        listed = everyone if view in ("complete", "partial") else tuple(w for w in everyone if w.ref in signals)
        maximum = len(triage.choices(available, patients, radius=radius, prefer="total"))
        inputs = {me: project(me, listed, patients, radius) for me in available}
        alternatives = {}
        offset = seed % len(ARMS)
        for mode in ARMS[offset:] + ARMS[:offset]:
            targets, costs = [], []
            for me in available:
                others, nearby = inputs[me]
                start = time.perf_counter_ns()
                ref = triage.select(me, others, nearby, radius=radius, prefer=mode)
                timing[mode].append(time.perf_counter_ns() - start)
                if ref:
                    if ref not in {p.ref for p in nearby}:
                        raise ValueError("A participant cannot respond to an unseen patient")
                    targets.append(ref)
                    costs.append(round(me.distance(tasks[ref])))
            reached = len(set(targets))
            if reached > maximum or (view == "complete" and mode in ("total", "latest") and reached != maximum):
                raise ValueError("Unexpected coverage relative to central bound")
            alternatives[mode] = (reached, len(targets)-reached, sum(costs), max(costs, default=0))
        result[view] = {"maximum": maximum, **alternatives}
    return result


def aggregate(blocks):
    result = {}
    for view in VIEWS:
        rows = {seed: v[view] for seed, v in blocks.items()}
        record = {"maximum": sum(v["maximum"] for v in rows.values())}
        baseline = {seed: v["nearest"][0] for seed, v in rows.items()}
        for arm in ARMS:
            columns = zip(*(v[arm] for v in rows.values()), strict=True)
            record[arm] = {k: sum(values) for k, values in zip(
                ("covered", "duplicate", "total", "last"), columns, strict=True)}
            if arm != "nearest":
                record[arm]["coverage_vs_nearest"] = stats.paired({s: v[arm][0] for s, v in rows.items()}, baseline)
        # Secondary comparison after observing the first run.
        record["exploratory_total_minus_greedy"] = stats.paired(
            {s: v["total"][0] for s, v in rows.items()}, {s: v["greedy"][0] for s, v in rows.items()})
        result[view] = record
    return result


def execute(config, output):
    cfg = Settings.model_validate(config)
    run = files.Run(output, cfg.model_dump())
    timing = {k: [] for k in ARMS}
    blocks = {i: compare(cfg, i, timing) for i in range(cfg.start, cfg.start + cfg.count)}
    files.save(output / "blocks.json", blocks)
    profile = {k: {"decisions": len(rows), "median_ns": stats.quantile(rows, .5),
                   "p95_ns": stats.quantile(rows, .95)} for k, rows in timing.items()}
    run.finish(stats.rounded(dict(config_sha256=run.config, views=aggregate(blocks))),
               [sys.modules[__name__], allocation, triage, stats, files], timing=stats.rounded(profile))
