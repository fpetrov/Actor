"""Measure expiry and admission behind an occupied actuator using the installed Actor SDK."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
import math
from pathlib import Path
import statistics
import sys
import time

from actor_autonomy import Call, Effect, Frame, Invoke, JobQueue, Recipe
from actor_autonomy import jobs, port, recipes
from actor_research import artifacts


CONFIG = dict(study="actor.pending.v1", repeats=40, capacities=[1, 8], lifetime_ms=10,
              admission_ms=35, occupied_ms=75, burst=32)


def recipe(name, lifetime=3.):
    return Recipe(name=name, lifetime=lifetime, steps=(Call(action=Invoke(name=name)),))


class Platform:
    """A single lease and an explicit release. No background world events."""
    def __init__(self):
        self.frame = Frame("owner", "trial", "field", 1, {}, ("cross", "stale", "fresh"))
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = []

    def read(self):
        return self.frame

    def validate(self, op):
        if op.name not in self.frame.legal or op.arguments:
            raise ValueError("Unknown action")

    async def wait_newer(self, after):
        raise RuntimeError("No observation waits in this test")

    async def dispatch(self, op, expected, progress):
        self.validate(op)
        if expected != self.frame or self.entered.is_set() and not self.release.is_set():
            raise RuntimeError("Stale or overlapping lease")
        self.calls.append(op.name)
        if op.name == "cross":
            self.entered.set()
            await self.release.wait()
        self.frame = replace(self.frame, sequence=self.frame.sequence + 1)
        return Effect(True, "arrived", self.frame.sequence)


async def trial(capacity, config):
    platform = Platform()
    lifetime = config["lifetime_ms"] / 1000
    stale, fresh = recipe("stale", lifetime), recipe("fresh")
    async with asyncio.timeout(4), JobQueue(platform, capacity=capacity) as queue:
        first = queue.submit(recipe("cross"))
        await platform.entered.wait()
        batch = [queue.submit(stale, priority=i) for i in range(capacity)]
        await asyncio.sleep(config["admission_ms"] / 1000)
        ready = sum(ticket.done for ticket in batch)
        space = capacity - queue.pending
        try:
            replacement = queue.submit(fresh)
        except asyncio.QueueFull:
            replacement = None
        await asyncio.sleep((config["occupied_ms"] - config["admission_ms"]) / 1000)
        platform.release.set()
        results = await asyncio.gather(*(ticket.wait() for ticket in batch))
        if (any(r.status != "expired" or r.calls or r.elapsed < lifetime for r in results)
                or (await first.wait()).status != "succeeded"
                or replacement and (await replacement.wait()).status != "succeeded"
                or platform.calls != (["cross", "fresh"] if replacement else ["cross"])):
            raise RuntimeError("Wrong expiration or execution result")
        return dict(resolved=ready, vacant=space, admitted=int(replacement is not None),
                    excess_ms=[round(1000 * (r.elapsed - lifetime), 4) for r in results])


async def burst(size):
    """Measure ordinary admission and cancellation when no deadline fires."""
    platform = Platform()
    work = recipe("fresh")
    async with JobQueue(platform, capacity=size) as queue:
        start = time.perf_counter()
        tickets = [queue.submit(work) for _ in range(size)]
        for ticket in tickets:
            if not ticket.cancel():
                raise RuntimeError("Expected a pending job")
        cost = (time.perf_counter() - start) * 1e6 / size
        if not all(ticket.done for ticket in tickets) or queue.pending or platform.calls:
            raise RuntimeError("Cancellation was not final")
        return round(cost, 4)


def stats(xs):
    return dict(median=round(statistics.median(xs), 4), p95=round(sorted(xs)[math.ceil(.95 * len(xs)) - 1], 4))


async def main(output):
    run = artifacts.Run(output, CONFIG)
    samples = {str(c): [] for c in CONFIG["capacities"]}
    costs = []
    for n in range(CONFIG["repeats"]):
        for c in CONFIG["capacities"][::1 if n % 2 else -1]:
            samples[str(c)].append(await trial(c, CONFIG))
        costs.append(await burst(CONFIG["burst"]))
    cases = {}
    for k, rows in samples.items():
        values = [x for row in rows for x in row["excess_ms"]]
        cases[k] = dict(trials=len(rows), tickets=len(values), excess_ms=stats(values),
                        **{key: sum(row[key] for row in rows) for key in ("resolved", "vacant", "admitted")})
    report = dict(config_sha256=run.config, cases=cases, submit_cancel_us=stats(costs))
    run.finish(report, [sys.modules[__name__], jobs, port, recipes, artifacts],
               timing=dict(samples=samples, submit_cancel_us=costs))
    artifacts.verify(output)
    print(artifacts.canonical(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    asyncio.run(main(parser.parse_args().output))
