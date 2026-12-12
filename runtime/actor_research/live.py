"""A shared stateless CPU scorer. Every pending item has exactly one owner."""
from __future__ import annotations

import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import time

from actor_vigil.counsel import SITUATIONS
from . import providers, strategy


def question(cue, seed):
    if cue.task not in SITUATIONS or cue.options != SITUATIONS[cue.task].actions:
        raise ValueError("Unknown prompt")
    hints = {
        "field": ("outside", "meeting"), "marked": ("culprit", "villager"),
        "work": ("work target met", "work incomplete"), "aid": ("kit in bag", "no kit"),
        "partners": ("have a pact", "no pact"), "sight": ("I identified culprit", "no identification"),
        "suspicion": ("strong suspect", "no strong suspect"), "conflict": ("source disputed", "no conflict"),
    }
    if set(cue.facts) != hints.keys() or not all(type(x) is bool for x in cue.facts.values()):
        raise ValueError("Expected the local finite state projection")
    features = [text[0 if cue.facts[k] else 1] for k, text in hints.items()]
    case = strategy.question(cue.task, seed)
    return replace(case, question=case.question + " My current state (" + ", ".join(features) + ").")


class LocalWorker:
    """Keep neural inference off the event loop and never queue unbounded work.

    A timed-out but running request remains charged. Serial CPU execution
    permits several owners to share one copy of read-only model weights.
    """

    def __init__(self, engine, *, seed=3371, capacity=4, calls=24, cycle=False, style="evidence"):
        if (type(capacity) is not int or not 1 <= capacity <= 8 or type(calls) is not int
                or not 1 <= calls <= 64 or type(seed) is not int or type(cycle) is not bool
                or type(style) is not str or style not in providers.SYSTEM):
            raise ValueError("Invalid local worker bounds")
        self.seed, self.capacity, self.calls, self.cycle = seed, capacity, calls, cycle
        self.style = style
        self._engine = engine
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="actor-local")
        self._pending = set()
        self._closed = False
        self.profile = Counter()
        self.times = []

    def _finish(self, future, start):
        self._pending.discard(future)
        if future.cancelled():
            self.profile["skipped"] += 1
            return
        if future.exception():
            self.profile["failed"] += 1
            return
        reply = future.result()
        if not isinstance(reply, providers.Reply):
            self.profile["failed"] += 1
            return
        self.profile["computed"] += 1
        self.profile.update(reply.usage)
        self.times.append(time.perf_counter() - start)

    async def __call__(self, cue):
        if self._closed:
            raise ValueError("Worker is closed")
        if self.profile["scheduled"] >= self.calls or len(self._pending) >= self.capacity:
            self.profile["saturated"] += 1
            return
        prompt = question(cue, self.seed)
        start = time.perf_counter()
        self.profile["scheduled"] += 1
        job = self._thread.submit(self._engine.answer, [prompt], self.style, cycle=self.cycle)
        result = asyncio.wrap_future(job)
        self._pending.add(result)
        self.profile["peak"] = max(self.profile["peak"], len(self._pending))
        result.add_done_callback(lambda f: self._finish(f, start))
        try:
            reply = await asyncio.shield(result)
        except asyncio.CancelledError:
            if not job.cancel():
                self.profile["abandoned"] += 1
            raise
        if (not isinstance(reply, providers.Reply) or reply.status != "completed"
                or type(reply.tools) is not int or reply.tools or set(reply.choices) != {"q00"}
                or type(reply.choices["q00"]) is not str or len(reply.choices["q00"]) != 1
                or reply.choices["q00"] not in "ABCDEF"[:len(cue.options)]):
            raise ValueError("Invalid constrained answer")
        return strategy.decode(prompt, reply.choices["q00"])

    async def close(self):
        self._closed = True
        if self._pending:
            await asyncio.gather(*tuple(self._pending), return_exceptions=True)
        self._thread.shutdown(wait=False, cancel_futures=True)
