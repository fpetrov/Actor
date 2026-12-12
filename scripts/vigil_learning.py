"""Real local Vigil training, validation and latency study with bounded room count.

Only the first participant in each training or validation room supplies an
example or trial. The other seat is an ordinary player. No repeated seats
from the same match can increase a promotion score.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
from statistics import fmean, median
import sys
import time

from actor_autonomy import JobQueue, Recipe, library
from actor_autonomy.jobs import meets
from actor_research import artifacts, stats
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import jobs, provision
import vigil_room as local

ARMS = ("reactive", "overlap", "macro", "reuse")
BASE = local.ROOT / "examples/vigil/provision.json"


async def ready(sessions, assignments):
    registry = SkillRegistry.discover()

    async def select(session, trade):
        scheduler = SkillScheduler(session, registry)
        for _ in range(6):
            if local.state(session).trade == trade:
                return
            result = await scheduler.run("vigil.interact", {"operation": "trade"})
            if result.status != "succeeded":
                break
        raise RuntimeError("Lobby trade selection failed")

    await asyncio.gather(*(select(s, t) for s, t in zip(sessions, assignments, strict=True)))
    views = await local.start_watch(sessions)
    if any(view.trade != trade or view.inventory or view.coins != 3
           for view, trade in zip(views, assignments, strict=True)):
        raise RuntimeError("Start condition was not met")


class Timed(library.Recorder):
    def __init__(self, env):
        super().__init__(env)
        self.intervals = []

    async def dispatch(self, operation, expected, progress):
        start = time.monotonic()
        try:
            return await super().dispatch(operation, expected, progress)
        finally:
            self.intervals.append((start, time.monotonic()))


async def evaluate(session, arm, db, spec, seconds):
    """Equal work. A controlled planning delay, with no inference charges."""
    env = Timed(jobs.port(session))
    script = Recipe.decode(BASE.read_bytes())
    start = time.monotonic()
    decisions = 0
    results = []

    async def plan():
        nonlocal decisions
        decisions += 1
        await asyncio.sleep(seconds)

    async with JobQueue(env) as queue:
        if arm in ("macro", "reuse"):
            if arm == "macro":
                await plan()
            else:
                script = db.find(spec, env)[0].recipe
            results.append(await queue.submit(script).wait())
        else:
            await plan()
            for i, step in enumerate(script.steps):
                # Speculation has no access to actuators. The job checks the
                # postcondition and the next dispatch checks current legality.
                task = asyncio.create_task(plan()) if arm == "overlap" and i + 1 < len(script.steps) else None
                try:
                    result = await queue.submit(Recipe(name="vigil.step", steps=(step,))).wait()
                    results.append(result)
                    if result.status != "succeeded":
                        break
                    if task is not None:
                        await task
                    elif i + 1 < len(script.steps):
                        await plan()
                finally:
                    if task is not None:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
    end = time.monotonic()
    intervals = env.intervals
    state = env.read()
    active = sum(b - a for a, b in intervals)
    gaps = [right[0] - left[1] for left, right in zip(intervals, intervals[1:])]
    confirmed = sum(r.confirmed for r in results)
    return stats.rounded({
        "arm": arm, "trade": state.facts["trade"], "simulated_plans": decisions,
        "success": (all(r.status == "succeeded" for r in results) and meets(state, spec.goal)
                    and confirmed == 4), "last": results[-1].reason, "confirmed": confirmed,
        "dispatches": len(intervals), "elapsed_s": end - start, "active_s": active,
        "outside_dispatch_s": end - start - active, "gaps_s": gaps,
        "initial_s": (intervals[0][0] if intervals else end) - start,
        "confirmed_per_minute": 60 * confirmed / (end - start),
    })


def summarize(rows):
    summary = {}
    for arm in ARMS:
        subset = [r for r in rows if r["arm"] == arm]
        gaps = [g for r in subset for g in r["gaps_s"]]
        summary[arm] = {
            "participants": len(subset), "successes": sum(r["success"] for r in subset),
            "confirmed": sum(r["confirmed"] for r in subset),
            "gaps": len(gaps), "median_gap_s": median(gaps) if gaps else None,
            "p95_gap_s": stats.quantile(gaps, .95),
            **{k: fmean(r[k] for r in subset) for k in ("simulated_plans", "elapsed_s", "active_s",
                "outside_dispatch_s", "initial_s", "confirmed_per_minute")}}
    return stats.rounded(summary)


async def study(player, directory, seconds, repetitions):
    config = {"study": "vigil.provision.v1", "train": 4, "validate": 16, "test": 6 * repetitions,
              "planning_seconds": seconds, "player_sha256": artifacts.checksum(player),
              "teacher_sha256": artifacts.checksum(BASE)}
    run = artifacts.Run(directory, config)
    spec = provision.provisions()
    examples = []
    for i in range(config["train"]):
        block = f"train-{i}"
        async with local.room(player, directory / block) as sessions:
            await ready(sessions, (i, i + 1))
            env = library.Recorder(jobs.port(sessions[0]))
            async with JobQueue(env) as queue:
                result = await queue.submit(Recipe.decode(BASE.read_bytes())).wait()
            examples.append((block, env.moves))
            print(block, result.status, result.reason, result.confirmed, flush=True)
    candidate = library.induce(spec, examples)
    del examples, env
    (directory / "candidate.json").write_bytes(candidate.body)
    trials = []
    for i in range(config["validate"]):
        block = f"validate-{i}"
        async with local.room(player, directory / block) as sessions:
            await ready(sessions, (i % 6, (i + 1) % 6))
            trial = await library.trial(spec, candidate, block, jobs.port(sessions[0]))
            trials.append(trial)
            artifacts.save(directory / block / "trial.json", asdict(trial))
            print(block, "passed" if trial.success else "failed", trial.ticks, flush=True)
    db = library.Library(directory / "library.sqlite")
    key = db.promote(spec, candidate, trials)
    del candidate, db
    reused = library.Library(directory / "library.sqlite")
    test = []
    for i in range(config["test"]):
        block = f"test-{i}"
        async with local.room(player, directory / block, seats=4) as sessions:
            arms = [(seat + i) % 4 for seat in range(4)]
            await ready(sessions, tuple((a + i) % 6 for a in arms))
            rows = await asyncio.gather(*(evaluate(s, ARMS[a], reused, spec, seconds)
                                          for s, a in zip(sessions, arms, strict=True)))
            artifacts.save(directory / block / "test.json", rows)
            test.extend(dict(r, room=i) for r in rows)
            print(block, [(r["arm"], r["confirmed"], r["last"]) for r in rows], flush=True)
    report = {"study": config["study"], "config_sha256": run.config,
              "version": key, "validation_success": sum(t.success for t in trials),
              "validation_total": len(trials), "test": summarize(test)}
    artifacts.save(directory / "attempts.json", {"validation": [asdict(t) for t in trials], "test": test})
    run.finish(report, [sys.modules[__name__], local, jobs, library, provision, artifacts, stats])
    artifacts.verify(directory)
    print(json.dumps(report), flush=True)
    if not all(r["success"] for r in test):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=.35)
    parser.add_argument("--repetitions", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    if not 0 <= args.seconds <= 3:
        parser.error("Set a simulated planning delay of 0 to 3 seconds")
    asyncio.run(study(args.player, args.output, args.seconds, args.repetitions))
