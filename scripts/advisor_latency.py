"""Bounded Director probe for a provider that needs time to cancel at a phase change."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
import math
from pathlib import Path
import statistics
import sys
import time

from actor_autonomy import Call, Effect, Frame, FrameStream, Invoke, Recipe
from actor_autonomy import director, jobs, port, recipes, stream
from actor_research import artifacts

CONFIG = dict(study="actor.advisor_latency.v1", runs=20, cleanup_ms=[0, 60, 260], timeout_ms=10)


def target(name, utility):
    return director.Goal(Recipe(name=name, steps=(Call(action=Invoke(name=name)),)), utility)


class Crossing(FrameStream):
    """A two-step adapter. The second step is urgent if the bridge closes."""
    def __init__(self, move):
        names = ("cross", "waitlist", "rest")
        super().__init__(Frame("a", "run", "open", 0, {}, names))
        self.move = move
        self.ready = asyncio.Event()
        self.calls = []

    def validate(self, action):
        if action.name not in self.read().legal or action.arguments:
            raise ValueError("Unknown action")

    async def dispatch(self, action, frame, progress):
        if frame != self.read():
            raise RuntimeError("Stale command")
        self.calls.append(action.name)
        if frame.sequence == 0:
            await self.ready.wait()
            self.start = time.monotonic()
            self.publish(replace(frame, sequence=1, **(dict(generation="closed", legal=("return",))
                                                      if self.move else {})))
        else:
            self.delay_ms = round((time.monotonic() - self.start) * 1000, 4)
            self.publish(replace(frame, sequence=2, status="terminated", outcome="home", legal=()))
        return Effect(True, "receipt", self.read().sequence)


async def sample(cleanup_ms):
    # A separate case suppresses its own timeout and returns a permitted request.
    move = cleanup_ms is not None
    env = Crossing(move)
    cleaned = asyncio.Event()

    async def advise(frame, options):
        if move:
            env.ready.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            if move:
                await asyncio.sleep(cleanup_ms / 1000)
                raise
            env.ready.set()
            return "rest"
        finally:
            cleaned.set()

    def agenda(frame):
        return director.Agenda(tuple(target(k, 10-i) for i, k in enumerate(frame.legal)), "change")

    spec = director.Advice(advise, budget=1, timeout=1. if move else CONFIG["timeout_ms"] / 1000)
    driver = director.Director(env, agenda, advice=spec)
    result = await driver.run(seconds=2)
    await asyncio.wait_for(cleaned.wait(), 1.)
    if (result.outcome != "home" or result.planner["requested"] != 1 or len(env.calls) != 2
            or env.calls[0] != "cross" or move and env.calls[1] != "return"):
        raise RuntimeError("Missing handoff or extra request")
    return dict(delay_ms=env.delay_ms, accepted=result.planner["accepted"],
                expired=result.planner["timeout"], quarantined=result.planner["quarantined"],
                used_late=int(env.calls[1] == "rest"))


async def main(output):
    run = artifacts.Run(output, CONFIG)
    samples = {str(ms): [] for ms in CONFIG["cleanup_ms"]}
    late = []
    for i in range(CONFIG["runs"]):
        for ms in CONFIG["cleanup_ms"][::1 if i % 2 else -1]:
            samples[str(ms)].append(await sample(ms))
        late.append(await sample(None))
    summary = {}
    for ms, data in samples.items():
        xs = sorted(r["delay_ms"] for r in data)
        summary[ms] = dict(median_ms=round(statistics.median(xs), 4), p95_ms=xs[math.ceil(.95 * len(xs))-1],
                           calls=len(xs), quarantined=sum(r["quarantined"] for r in data))
    report = dict(config_sha256=run.config, handoff=summary,
                  overrun={k: sum(r[k] for r in late) for k in ("accepted", "expired", "used_late")})
    run.finish(report, [sys.modules[__name__], artifacts, director, stream, jobs, port, recipes],
               timing=dict(handoff=samples, overrun=late))
    artifacts.verify(output)
    print(artifacts.canonical(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    asyncio.run(main(parser.parse_args().output))
