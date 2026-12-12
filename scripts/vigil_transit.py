"""Evaluate one-transfer policies on all ordered trips on a measured Vigil map."""
from __future__ import annotations

import argparse
from collections import defaultdict
from itertools import permutations, product
import math
from pathlib import Path
from statistics import fmean
import sys
from time import perf_counter_ns
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from actor_autonomy import transit
from actor_research import artifacts as files, stats
from actor_vigil import handbook as rules, travel
from actor_vigil.play import distance


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class Node(Record):
    x: float = Field(ge=0, le=10000)
    y: float = Field(ge=0, le=10000)
    roost: int = Field(ge=-1, le=4)


class Matrix(Record):
    version: Literal[1, 2]
    speed: float
    duration: float
    radius: float
    hz: int = Field(ge=1, le=256)
    seed: int = Field(ge=0, lt=2**31)
    points: list[Node] = Field(min_length=2, max_length=96)
    ticks: list[int]
    boarding: list[bool]
    extra: list[int] | None = None

    @model_validator(mode="after")
    def check_grid(self):
        n = len(self.points)
        if (self.speed != rules.handbook().changedSpeed or
                not math.isclose(self.duration, rules.handbook().flightSeconds, abs_tol=1e-6)
                or self.radius != travel.ENTRY_RADIUS):
            raise ValueError("Inconsistent movement rules")
        if len({(p.x, p.y) for p in self.points}) != n:
            raise ValueError("Duplicate site")
        gates = [p.roost for p in self.points if p.roost >= 0]
        if len(set(gates)) != len(gates) or len(gates) < 2:
            raise ValueError("Expected distinct open roosts")
        if (len(self.ticks) != n*n or len(self.boarding) != n*n or
                (self.version == 2) != (self.extra is not None) or self.extra is not None and len(self.extra) != n*n):
            raise ValueError("Incomplete cost matrix")
        for k, (ticks, valid) in enumerate(zip(self.ticks, self.boarding, strict=True)):
            i, j = divmod(k, n)
            start, goal = self.points[i], self.points[j]
            extra = self.extra[k] if self.extra else 0
            if (not -1 <= ticks <= 50 * self.hz or ticks == 0 and distance(start, goal) > self.radius + .001
                    or i == j and (ticks != 0 or valid != (goal.roost >= 0))
                    or valid and (goal.roost == -1 or ticks == -1)
                    or not -1 <= extra <= 3 * self.hz
                    or self.extra and (extra != 0) != (not valid and goal.roost >= 0)
                    or extra > 0 and ticks < 0):
                raise ValueError("Invalid travel entry")
        return self


class Design(Record):
    study: Literal["vigil.transit.v1"]
    radius: float
    minimum_saving_s: float = Field(ge=0)
    approach_factor: float = Field(ge=1, le=8)
    reserve_s: float = Field(ge=0)
    cooldowns_s: list[int] = Field(min_length=1, max_length=8)
    horizons_s: list[int] = Field(min_length=1, max_length=8)
    failed_leg_s: float = Field(ge=1, le=1000)
    clock_rate: int
    latency_samples: int = Field(ge=1, le=20000)

    @model_validator(mode="after")
    def panel(self):
        for times, primary in ((self.cooldowns_s, 0), (self.horizons_s, 60)):
            if primary not in times or len(times) != len(set(times)) or not all(0 <= t <= 3600 for t in times):
                raise ValueError("Missing primary or invalid time grid")
        if self.radius != travel.ENTRY_RADIUS or self.clock_rate != 180:
            raise ValueError("Review the adapter's travel assumptions")
        return self


def policies(start, target, pads, design, speed, cooldown, horizon):
    # Public features only. No path lengths, hidden states or boarding labels.
    direct = max(0., distance(start, target) - design.radius) / speed
    options = travel.links(start, target, pads, speed=speed, ready_in=cooldown, within=design.radius)
    near = min(options, key=lambda link: (distance(start, pads[link.entry]), link.entry,
                                          distance(pads[link.exit], target), link.exit))
    t = near.via
    if not direct or t.access < cooldown or t.access + t.crossing + t.onward > horizon:
        near = None

    def planned(**costs):
        choice = travel.route(direct, options, horizon=horizon, **costs)
        return next((link for link in options if choice.transfer is link.via), None)

    return {"walk": None, "nearest": near, "estimate": planned(
        minimum_saving=0., reserve=0., access_factor=1.), "guard": planned(
        minimum_saving=design.minimum_saving_s, reserve=design.reserve_s, access_factor=design.approach_factor)}


def measure(matrix, design, i, j, transfer, indices, cooldown, *, retry):
    """Return seconds, ineligible leg, launch and unexpected cooldown."""
    n = len(matrix.points)

    def walk(a, b):
        steps = matrix.ticks[a*n + b]
        return (design.failed_leg_s, True) if steps < 0 else (steps / matrix.hz, False)

    if transfer is None:
        return (*walk(i, j), False, False)
    src, dst = transfer
    a, b = indices[src], indices[dst]
    k = i*n + a
    access, failed = walk(i, a)
    if not matrix.boarding[k]:
        if retry and matrix.extra[k] > 0:
            access += matrix.extra[k] / matrix.hz
        else:
            return design.failed_leg_s, True, False, False
    if access < cooldown:
        onward, blocked = walk(a, j)
        return access + onward, failed or blocked, False, True
    onward, blocked = walk(b, j)
    return access + rules.handbook().flightSeconds + onward, failed or blocked, True, False


def aggregate(rows):
    return dict(trips=len(rows), mean_s=fmean(r[0] for r in rows), p95_s=stats.quantile([r[0] for r in rows], .95),
                inaccessible=sum(r[1] for r in rows), flights=sum(r[2] for r in rows),
                early=sum(r[3] for r in rows), slower_than_walk=sum(r[4] > .5 for r in rows),
                faster_than_walk=sum(r[4] < -.5 for r in rows), missed=sum(r[5] for r in rows),
                regret_s=fmean(r[6] for r in rows))


def evaluate(matrix, design, *, retry=False):
    if retry and not matrix.extra:
        raise ValueError("The fixture did not measure a second approach")
    points = matrix.points
    indices = {p.roost: i for i, p in enumerate(points) if p.roost >= 0}
    pads = {k: points[v] for k, v in indices.items()}
    options = tuple(permutations(sorted(pads), 2))
    grids = {}
    for cooldown, horizon in product(design.cooldowns_s, design.horizons_s):
        rows = defaultdict(list)
        for i, j in permutations(range(len(points)), 2):
            choices = policies(points[i], points[j], pads, design, matrix.speed, cooldown, horizon)
            score = {pair: measure(matrix, design, i, j, pair, indices, cooldown, retry=retry)
                     for pair in (None, *options)}
            walk = score[None][0]
            reference = min([score[None], *(s for s in score.values()
                            if s[2] and not s[1] and s[0] <= horizon)], key=lambda s: s[0])
            for mode in [*choices, "reference"]:
                picked = choices.get(mode)
                observed = reference if mode == "reference" else score[(picked.entry, picked.exit) if picked else None]
                elapsed = observed[0]
                rows[mode].append((*observed, elapsed - walk, elapsed > horizon, elapsed - reference[0]))
        grids[f"{cooldown}/{horizon}"] = {k: aggregate(v) for k, v in rows.items()}
    primary = grids["0/60"]
    admissible = [mode for mode in ("nearest", "estimate", "guard") if not primary[mode]["inaccessible"]
                  and primary[mode]["mean_s"] <= primary["walk"]["mean_s"]]
    winner = min(admissible, key=lambda k: (primary[k]["slower_than_walk"], primary[k]["mean_s"], k),
                 default="walk")
    return stats.rounded(dict(primary="0/60", recommended=winner, grid=grids))


def profile(matrix, design):
    nodes = matrix.points
    pads = {p.roost: p for p in nodes if p.roost >= 0}
    pairs = list(permutations(range(len(nodes)), 2))
    times = []
    for k in range(design.latency_samples):
        i, j = pairs[k % len(pairs)]
        start = perf_counter_ns()
        links = travel.links(nodes[i], nodes[j], pads, speed=matrix.speed, ready_in=0)
        travel.route(max(0., distance(nodes[i], nodes[j]) - design.radius) / matrix.speed, links, horizon=60.)
        times.append((perf_counter_ns()-start)/1000.)
    return stats.rounded(dict(calls=len(times), p50_us=stats.quantile(times, .5),
                              p95_us=stats.quantile(times, .95), worst_us=max(times)))


def rules_digest(book, version, design):
    if book.clock.daySeconds != design.clock_rate:
        raise ValueError("Scene duration differs from the measured clock")
    if version == book.version:
        return files.digest(book.model_dump(mode="json"))
    if version == 1 and book.version == 2:
        # Historical matrices use only the public v1 fields. Preserve every
        # one of them so any change of physics still breaks the replay.
        previous = book.model_dump(mode="json", exclude={"clock", "speech"})
        previous["version"] = 1
        return files.digest(previous)
    raise ValueError("Unknown travel handbook version")


def main(config, matrix, output, rules_version=2):
    design = Design.model_validate(files.read_json(config))
    data = files.read_json(matrix)
    world = Matrix.model_validate(data)
    first = evaluate(world, design)
    retry = evaluate(world, design, retry=True) if world.extra else None
    plan = dict(**design.model_dump(), matrix_sha256=files.digest(data),
                rules_sha256=rules_digest(rules.handbook(), rules_version, design))
    out = files.Run(output, plan)
    files.save(output / "matrix.json", data)
    report = dict(config_sha256=out.config, points=len(world.points), legs=len(world.ticks),
                  stalled=world.ticks.count(-1), blocked=sum(1 for k, ready in enumerate(world.boarding)
                  if not ready and world.points[k % len(world.points)].roost >= 0), first=first, retry=retry)
    timing = profile(world, design)
    out.finish(report, [sys.modules[__name__], transit, travel, rules, stats, files], timing=timing)
    files.verify(output)
    print(report["points"], report["stalled"], report["blocked"], first["recommended"],
          retry and retry["recommended"], timing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--matrix", required=True, type=Path)
    parser.add_argument("--rules-version", type=int, choices=(1, 2), default=2,
                        help="use 1 to replay the archived matrices collected before handbook v2")
    parser.add_argument("--output", required=True, type=Path)
    main(**vars(parser.parse_args()))
