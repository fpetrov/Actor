"""Nonblocking choices for short-lived opportunities in an observation loop."""
from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
import math
import time

from .port import Frame, Scalar, _key, freeze, identifier

PENDING = object()


@dataclass(frozen=True, slots=True)
class Cue:
    """Explicit feature projection. Only this value crosses the policy boundary."""
    task: str
    options: tuple[str, ...]
    facts: Mapping[str, Scalar] = field(default_factory=dict)

    def __post_init__(self):
        identifier(self.task)
        if (type(self.options) is not tuple or not 2 <= len(self.options) <= 32
                or len(self.options) != len(set(self.options))):
            raise ValueError("Require a bounded mask of distinct actions")
        for option in self.options:
            identifier(option)
        object.__setattr__(self, "facts", freeze(self.facts, 24))


@dataclass(frozen=True)
class _Request:
    token: str
    guard: object
    cue: Cue
    boundary: tuple[str, str, str]
    task: asyncio.Task
    deadline: float


class Opportunity:
    """One owner, one advisory at a time. Poll only after an observation.

    PENDING asks the caller to defer *this choice*. An expired, superseded
    or invalid result yields None, allowing the normal local policy to act.
    Each token can start at most one provider call over the entire episode.
    """

    def __init__(self, select: Callable[[Cue], Awaitable[str | None]], *, budget: int,
                 seconds: float, clock=time.monotonic):
        if (not callable(select) or type(budget) is not int or not 1 <= budget <= 256
                or type(seconds) not in (int, float) or not math.isfinite(seconds)
                or not .01 <= seconds <= 60):
            raise ValueError("Invalid choice budget")
        self.select, self.budget, self.seconds = select, budget, seconds
        self.clock = clock
        self._scope = self._active = None
        self._seen = set()
        self._tasks = set()
        self._closed = False
        self._sequence = -1
        self.metrics = Counter()

    def _done(self, task):
        self._tasks.discard(task)
        if not task.cancelled():
            task.exception()

    async def _query(self, cue, deadline):
        remaining = deadline - self.clock()
        if remaining <= 0:
            raise TimeoutError
        async with asyncio.timeout(remaining) as budget:
            answer = await self.select(cue)
        if budget.expired() or self.clock() >= deadline:
            raise TimeoutError
        return answer

    def discard(self, reason="stale"):
        current, self._active = self._active, None
        if current is not None:
            self.metrics[reason] += 1
            current.task.cancel()

    @property
    def active(self) -> bool:
        """True until the caller collects or discards the current choice.

        A completed answer still needs a final observation and guard check.
        """
        return self._active is not None

    def poll(self, frame: Frame, token: str, cue: Cue, *, guard=None):
        """Guard stays private. Use an immutable receipt/recipient key."""
        _key(token)
        if self._closed or not isinstance(cue, Cue):
            raise ValueError("Closed or invalid advisory")
        if self._scope is None:
            self._scope = frame.boundary[:2]
        if frame.boundary[:2] != self._scope or frame.sequence < self._sequence:
            self.discard()
            raise ValueError("An advisory cannot cross owners, episodes or rewinds")
        self._sequence = frame.sequence
        active = self._active
        if frame.status != "playing":
            self.discard()
            return None
        now = self.clock()
        if active is not None:
            if (frame.boundary != active.boundary or active.token != token
                    or active.cue != cue or active.guard != guard):
                self.discard()
                return None
            if now >= active.deadline:
                self.discard("expired")
                return None
            if not active.task.done():
                return PENDING
            self._active = None
            try:
                answer = active.task.result()
            except (TimeoutError, asyncio.CancelledError):
                self.metrics["expired"] += 1
            except Exception:
                self.metrics["failed"] += 1
            else:
                if type(answer) is str and answer in cue.options:
                    self.metrics["accepted"] += 1
                    return answer
                self.metrics["abstained" if answer is None else "invalid"] += 1
            return None
        # A cancelled provider that ignores cancellation cannot fill a queue.
        if token in self._seen or len(self._seen) >= self.budget or self._tasks:
            return None
        self._seen.add(token)
        self.metrics["requested"] += 1
        deadline = now + self.seconds
        task = asyncio.create_task(self._query(cue, deadline))
        self._tasks.add(task)
        task.add_done_callback(self._done)
        self._active = _Request(token, guard, cue, frame.boundary, task, deadline)
        return PENDING

    async def close(self):
        self._closed = True
        self.discard("closed")
        if self._tasks:
            _, pending = await asyncio.wait(tuple(self._tasks), timeout=.25)
            if pending:
                self.metrics["quarantined"] += len(pending)
