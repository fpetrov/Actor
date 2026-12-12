"""Trace stop and steering receipts on matched routes with four real guests.

The evaluator records commands and outcomes after each block. No extra
information reaches a pilot. An arrived waypoint is verified in Player.walk
before sending the stop, including in the confirm-stop condition.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import math
from pathlib import Path
import statistics
import sys
import time

from actor.core.v1 import actor_pb2 as core
from actor_research import artifacts
from actor_runtime import mailbox, session, skills
from actor_vigil import NAVIGATE, pb, play
import vigil_learning
import vigil_room as local
import vigil_study

LEGS = 8
OFFSET = 24
RADIUS = 7
MODES = ("eager", "confirm")


class Trace:
    """Count only observed outgoing navigation commands and exactly one outcome per ID."""
    def __init__(self):
        self.records = {}
        self.error = False

    def issue(self, key, stop):
        if key in self.records:
            raise ValueError("Repeated command ID")
        self.records[key] = ["stop" if stop else "steer", None]

    def __call__(self, phase, fields):
        key = fields.get("command_id")
        if key not in self.records:
            return
        if phase == "command_discarded" and fields["error_code"] == "CommandSupersededBeforeSend":
            status = "local"
        elif phase == "command_result":
            if fields["status"] == core.COMMAND_STATUS_ACCEPTED:
                status = "accepted"
            elif (fields["status"] == core.COMMAND_STATUS_REJECTED and
                  fields["error_code"] == "CommandSuperseded"):
                status = "bridge"
            else:
                status = "other"
        elif phase in ("command_discarded", "command_result_evicted"):
            status = "other"
        else:
            return
        if self.records[key][1] is not None:
            self.error = True
        self.records[key][1] = status

    def complete(self):
        return bool(self.records) and all(status for _, status in self.records.values())

    def counts(self):
        if self.error or not self.complete():
            raise ValueError("Duplicate or missing navigation outcome")
        return dict(Counter(f"{action}_{status}" for action, status in self.records.values()))


class Observed:
    def __init__(self, context, trace):
        self.context, self.trace = context, trace

    def __getattr__(self, name):
        return getattr(self.context, name)

    def command(self, cap, request, **kw):
        if cap != NAVIGATE or type(request) is not pb.NavigateCommand:
            raise ValueError("Unexpected capability in navigation probe")
        key = self.context.command(cap, request, **kw)
        self.trace.issue(key, request.stop)
        return key


class Empty(skills.SkillModel):
    pass


class Chain(skills.ActorSkill):
    player = None

    def __init__(self, trace, origin, confirm):
        self.trace, self.origin, self.confirm = trace, origin, confirm
        self.reached = 0

    async def execute(self, context, arguments):
        self.player = play.Player(Observed(context, self.trace))
        x, y = self.origin
        for leg in range(LEGS):
            target = play.Destination(place="point", x=x + (0 if leg % 2 else OFFSET), y=y, within=RADIUS)
            await self.player.walk(target, seconds=3, confirm_stop=self.confirm)
            self.reached += 1
        return Empty()

    async def cleanup(self, context):
        if self.player is not None:
            self.player.cleanup()


def order(seat):
    a, b = MODES[::1 if seat % 2 == 0 else -1]
    return a, b, b, a


async def block(owner, origin, seat, index):
    trace = Trace()
    mode = order(seat)[index]
    route = Chain(trace, origin, mode == "confirm")
    registry = skills.SkillRegistry()
    registry.register(skills.SkillDefinition("measure.route", "1.0.0", "Measure consecutive field legs",
        Empty, Empty, lambda: route, play.READ + (play.MOVE,), (NAVIGATE,), timeout_seconds=24))
    scheduler = skills.SkillScheduler(owner, registry)
    if owner.trace_sink is not None or owner.trace_errors:
        raise RuntimeError("Trace sink unavailable")
    sent = owner.commands_sent
    owner.trace_sink = trace
    try:
        start = time.monotonic()
        result = await scheduler.run("measure.route", {})
        elapsed = time.monotonic() - start
        if result.status != "succeeded" or route.reached != LEGS:
            raise RuntimeError(f"Seat {seat} stopped at {route.reached}/{LEGS} ({result.reason})")
        await local.wait_until(trace.complete, 2, "all navigation receipts")
        counts = trace.counts()
        if owner.trace_errors or owner.commands_sent - sent != sum(n for k, n in counts.items()
                                                                 if not k.endswith("_local")):
            raise RuntimeError("Navigation trace does not reconcile with wire count")
        if sum(n for k, n in counts.items() if k.startswith("stop_")) != LEGS:
            raise RuntimeError("Expected one stop for each nontrivial leg")
        return dict(seat=seat, block=index, mode=mode, legs=route.reached, counts=counts,
                    ms=round(1000 * elapsed, 2))
    finally:
        owner.trace_sink = None


def summary(rows):
    result = {}
    for mode in MODES:
        subset = [r for r in rows if r["mode"] == mode]
        counts = sum((Counter(r["counts"]) for r in subset), Counter())
        result[mode] = dict(blocks=len(subset), legs=sum(r["legs"] for r in subset), counts=counts,
                            median_ms=round(statistics.median(r["ms"] for r in subset), 2))
    return result


def verify_blocks(config, report):
    """Require every counterbalanced condition before comparing the two time distributions."""
    seeds = config["seeds"]
    expected = {(seed, seat, block) for seed in seeds for seat in range(4) for block in range(4)}
    if (config["study"] != "vigil.stops.v1" or config["seats"] != 4 or config["legs"] != LEGS
            or config["offset"] != OFFSET or config["radius"] != RADIUS
            or not 1 <= len(seeds) <= 8 or len(set(seeds)) != len(seeds)
            or config["order"] != [list(order(i)) for i in range(4)]):
        raise ValueError("Unexpected steering schedule")
    keys = {kind + "_" + status for kind in ("steer", "stop")
            for status in ("local", "bridge", "other", "accepted")}
    for row in report["blocks"]:
        slot = row["seed"], row["seat"], row["block"]
        counts = row["counts"]
        if (slot not in expected or row["legs"] != LEGS or row["mode"] != order(slot[1])[slot[2]]
                or type(row["ms"]) not in (int, float) or not math.isfinite(row["ms"]) or row["ms"] <= 0
                or set(counts) - keys or any(type(v) is not int or v < 0 for v in counts.values())
                or counts.get("steer_accepted", 0) < LEGS
                or sum(n for k, n in counts.items() if k.startswith("stop_")) != LEGS
                or row["mode"] == "confirm" and counts.get("stop_accepted") != LEGS):
            raise ValueError("Incomplete or inconsistent route block")
        expected.remove(slot)
    if expected or summary(report["blocks"]) != report["results"]:
        raise ValueError("Failed to reproduce stop comparison")


async def run(player, output, seeds):
    if not 1 <= len(seeds) <= 8 or len(set(seeds)) != len(seeds):
        raise ValueError("Use one to eight distinct starts")
    archive = artifacts.Run(output, dict(study="vigil.stops.v1", build=vigil_study.identify(player),
        seeds=seeds, seats=4, order=[order(i) for i in range(4)], legs=LEGS, offset=OFFSET, radius=RADIUS))
    rows = []
    for seed in seeds:
        async with local.room(player, output / str(seed), seats=4, seed=seed) as players:
            await vigil_learning.ready(players, range(4))
            origins = [(local.state(s).position.x, local.state(s).position.y) for s in players]
            for index in range(len(order(0))):
                values = await asyncio.gather(*(block(owner, origins[i], i, index)
                                                for i, owner in enumerate(players)))
                rows.extend(dict(seed=seed, **v) for v in values)
                print(seed, index, summary(values), flush=True)
    results = summary(rows)
    archive.finish(dict(config_sha256=archive.config, results=results, blocks=rows),
        [sys.modules[__name__], local, vigil_learning, vigil_study, play, session, skills, mailbox, artifacts])
    artifacts.verify(output)
    print(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=[711, 712, 713])
    args = parser.parse_args()
    asyncio.run(run(args.player, args.output, args.seeds))
