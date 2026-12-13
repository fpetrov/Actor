"""Exercise the event-loop turn between a macro starting and entering its actuator.

Select the implementation with PYTHONPATH. No network, real-time sleeps or game.
"""
import argparse
import asyncio
from collections import Counter
from dataclasses import replace
import json
import statistics

from actor_autonomy import Call, Check, Effect, Frame, Invoke, JobQueue, Recipe

CASES = ("control", "cancel", "urgent", "fulfilled", "unrelated", "forbidden")
FIRST = Recipe(name="delivery", steps=(Call(action=Invoke(name="pack")),),
               goal=(Check(fact="packed", value=True),))
URGENT = Recipe(name="rescue", steps=(Call(action=Invoke(name="help")),))


class Basket:
    def __init__(self):
        self.frame = Frame("guest", "day1", "field", 1, {"packed": False}, ("pack", "help"))
        self.entered, self.applied = [], []

    def read(self):
        return self.frame

    def update(self, **fields):
        self.frame = replace(self.frame, sequence=self.frame.sequence + 1, **fields)

    def validate(self, op):
        if op.name not in ("pack", "help") or op.arguments:
            raise ValueError("Unknown operation")

    async def wait_newer(self, after):
        raise AssertionError("This script never requests an observation wait")

    async def dispatch(self, op, expected, progress):
        self.entered.append(op.name)
        if expected != self.frame or op.name not in self.frame.legal:
            return Effect(False, "stale", self.frame.sequence, retryable=True)
        self.applied.append(op.name)
        self.update(facts={"packed": op.name == "pack"})
        return Effect(True, "observed", self.frame.sequence)


async def probe(case):
    basket = Basket()
    async with JobQueue(basket) as queue:
        first = queue.submit(FIRST)

        async def intervene():
            if queue.active_id != first.id or basket.entered:
                raise RuntimeError("This event-loop configuration did not reproduce the target interleaving")
            if case == "urgent":
                return queue.submit(URGENT, priority=90, interrupt=True)
            if case == "cancel" and not first.cancel():
                raise RuntimeError("Cancellation refused")
            if case == "fulfilled":
                basket.update(facts={"packed": True})
            if case == "unrelated":
                basket.update(facts={"packed": False, "weather": "snow"})
            if case == "forbidden":
                basket.update(legal=("help",))

        other = await asyncio.create_task(intervene())
        result = await first.wait()
        if other and ((await other.wait()).confirmed != 1 or basket.applied[-1:] != ["help"]):
            raise RuntimeError("Urgent replacement did not complete")
        return result, int("pack" in basket.entered), int("pack" in basket.applied)


async def measure(repeats):
    rows = {case: [] for case in CASES}
    for i in range(repeats):
        for case in CASES[i % len(CASES):] + CASES[:i % len(CASES)]:
            rows[case].append(await probe(case))
    report = {}
    for case, samples in rows.items():
        results, entered, applied = zip(*samples)
        us = sorted(1e6 * r.elapsed for r in results)
        report[case] = dict(entered=sum(entered), applied=sum(applied),
                            calls=sum(r.calls for r in results), confirmed=sum(r.confirmed for r in results),
                            reasons=Counter(r.reason for r in results), median_us=round(statistics.median(us), 2),
                            p95_us=round(us[(95 * len(us) - 1) // 100], 2))
    return dict(study="actor.macro_entry.v1", repeats=repeats, cases=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 10000:
        parser.error("Choose between one and 10,000 repetitions per condition")
    print(json.dumps(asyncio.run(measure(args.repeats)), sort_keys=True, indent=2))
