"""Priority macro jobs for a single actuator with bounded progress and teardown."""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
import math
import time
from typing import Literal

from .port import Effect, Environment, Frame
from .recipes import Call, Check, Recipe, Wait

Status = Literal["succeeded", "failed", "cancelled", "expired", "blocked"]


@dataclass(frozen=True, slots=True)
class Update:
    sequence: int
    job: int
    event: str
    step: int
    code: str
    seconds: float
    progress: float | None = None


@dataclass(frozen=True, slots=True)
class Result:
    job: int
    recipe: str
    status: Status
    reason: str
    calls: int
    confirmed: int
    skipped: int
    fallbacks: int
    retries: int
    elapsed: float
    queued: float
    acting: float
    waiting: float


@dataclass(slots=True)
class _Work:
    id: int
    recipe: Recipe
    priority: int
    submitted: float
    origin: Frame
    done: asyncio.Future
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    reason: str = ""
    started: float = 0
    index: int = 0
    calls: int = 0
    confirmed: int = 0
    skipped: int = 0
    fallbacks: int = 0
    retries: int = 0
    acting: float = 0
    waiting: float = 0
    last_sequence: int = 0

    @property
    def deadline(self):
        return self.submitted + self.recipe.lifetime


class Ticket:
    """Waiting can be abandoned without cancelling work. Cancellation is explicit."""
    def __init__(self, work: _Work, cancel):
        self.id = work.id
        self._done = work.done
        self._cancel = cancel

    def cancel(self):
        return self._cancel(self.id)

    @property
    def done(self):
        return self._done.done()

    async def wait(self) -> Result:
        return await asyncio.shield(self._done)


class _Exit(Exception):
    def __init__(self, status: Status, reason: str):
        self.status, self.reason = status, reason


def meets(frame: Frame, checks: tuple[Check, ...]):
    return all(c.holds(frame) for c in checks)


class JobQueue:
    """Serialize one environment. A higher priority can explicitly interrupt.

    Expiry includes queue time. Operations can be repeated only after a known
    no-effect response. An adapter that cannot drain is quarantined permanently.
    """

    def __init__(self, environment: Environment, *, capacity=16, history=256, drain_seconds=2.0):
        if type(capacity) is not int or not 1 <= capacity <= 64:
            raise ValueError("Invalid queue capacity")
        if type(history) is not int or not 4 <= history <= 4096:
            raise ValueError("Invalid history size")
        if type(drain_seconds) not in (int, float) or not 0 < drain_seconds <= 30:
            raise ValueError("Invalid cleanup deadline")
        self.environment = environment
        self.capacity, self._drain = capacity, drain_seconds
        self._pending: list[_Work] = []
        self._active: _Work | None = None
        self._worker: asyncio.Task | None = None
        self._alarm: asyncio.TimerHandle | None = None
        self._due = math.inf
        self._closed = self._poisoned = False
        self._counter = self._sequence = 0
        self._history = deque(maxlen=history)
        self._signal = asyncio.Event()

    async def __aenter__(self):
        if self._closed:
            raise RuntimeError("Queue is closed")
        return self

    async def __aexit__(self, *exc):
        await self.close()

    @property
    def healthy(self):
        return not self._poisoned and not self._closed

    @property
    def active_id(self):
        return self._active.id if self._active else None

    @property
    def pending(self):
        return len(self._pending)

    def updates(self, after=0) -> tuple[Update, ...]:
        return tuple(event for event in self._history if event.sequence > after)

    async def wait_updates(self, after: int, *, seconds=30.0) -> tuple[Update, ...]:
        if type(after) is not int or after < 0 or not 0 < seconds <= 600:
            raise ValueError("Invalid update cursor or duration")
        try:
            async with asyncio.timeout(seconds):
                while self._sequence <= after and self.healthy:
                    await self._signal.wait()
        except TimeoutError:
            return ()
        return self.updates(after)

    def _publish(self, job, event, code="", *, progress=None):
        self._sequence += 1
        self._history.append(Update(self._sequence, job.id, event, job.index, code,
                                    time.monotonic() - job.submitted, progress))
        self._signal.set()
        self._signal = asyncio.Event()

    def _schedule_expiry(self):
        # Only a busy worker can leave jobs pending across event loop turns.
        # One alarm covers the buffer, including an actuator draining on cancellation.
        due = min(w.deadline for w in self._pending) if self._active and self._pending else math.inf
        if due == self._due:
            return
        if self._alarm is not None:
            self._alarm.cancel()
            self._alarm = None
        self._due = due
        if due < math.inf:
            self._alarm = asyncio.get_running_loop().call_later(max(0., due - time.monotonic()), self._wake)

    def _wake(self):
        self._alarm, self._due = None, math.inf
        self._expire_pending()
        # A loop may deliver a timer slightly early. Never shorten a lifetime.
        self._schedule_expiry()

    def _expire_pending(self):
        if not self._pending:
            return
        now = time.monotonic()
        if self._alarm is not None and now < self._due:
            return
        for job in tuple(self._pending):
            if job.deadline <= now:
                self._pending.remove(job)
                self._finish(job, "expired", "lifetime")

    def submit(self, recipe: Recipe, *, priority: int = 0, interrupt: bool = False) -> Ticket:
        if not self.healthy:
            raise RuntimeError("Queue closed or adapter unavailable")
        if type(priority) is not int or not 0 <= priority <= 100 or type(interrupt) is not bool:
            raise ValueError("Invalid priority or interrupt")
        if not isinstance(recipe, Recipe):
            raise ValueError("A typed recipe is required")
        owned = recipe.checked(self.environment)
        frame = self.environment.read()
        if frame.status != "playing":
            raise ValueError("Episode already closed")
        loop = asyncio.get_running_loop()
        # A producer can beat an already-due timer on the same loop turn.
        self._expire_pending()
        if len(self._pending) >= self.capacity:
            # No unbounded backlog. Only an explicitly urgent request can evict.
            victim = min(self._pending, key=lambda w: (w.priority, -w.id))
            if not interrupt or priority <= victim.priority:
                raise asyncio.QueueFull
            self._pending.remove(victim)
            self._finish(victim, "cancelled", "displaced")
        self._counter += 1
        job = _Work(self._counter, owned, priority, time.monotonic(), frame, loop.create_future())
        self._pending.append(job)
        self._publish(job, "queued")
        self._schedule_expiry()
        if interrupt and self._active and priority > self._active.priority:
            self._request_stop(self._active, "preempted")
        if self._worker is None or self._worker.done():
            self._worker = loop.create_task(self._run(), name="actor-job-worker")
        return Ticket(job, self.cancel)

    def cancel(self, job_id: int) -> bool:
        if type(job_id) is not int or job_id < 1:
            return False
        if self._active and self._active.id == job_id:
            return self._request_stop(self._active, "cancelled")
        job = next((w for w in self._pending if w.id == job_id), None)
        if job is None:
            return False
        self._pending.remove(job)
        self._schedule_expiry()
        if time.monotonic() >= job.deadline:
            self._finish(job, "expired", "lifetime")
            return False
        self._finish(job, "cancelled", "cancelled")
        return True

    def _request_stop(self, job, reason):
        if job.stop.is_set():
            return False
        job.reason = reason
        job.stop.set()
        self._publish(job, "stopping", reason)
        return True

    async def close(self):
        self._closed = True
        if self._active:
            self._request_stop(self._active, "queue_closed")
        self._clear("queue_closed")
        self._signal.set()
        if self._worker is not None:
            await asyncio.shield(self._worker)

    def _clear(self, reason):
        self._expire_pending()
        for job in self._pending:
            self._finish(job, "cancelled", reason)
        self._pending.clear()
        self._schedule_expiry()

    def _finish(self, job: _Work, status: Status, reason: str):
        end = time.monotonic()
        result = Result(job.id, job.recipe.name, status, reason, job.calls, job.confirmed,
                        job.skipped, job.fallbacks, job.retries, end - job.submitted,
                        (job.started or end) - job.submitted, job.acting, job.waiting)
        self._publish(job, status, reason)
        job.done.set_result(result)

    async def _run(self):
        while self._pending and self.healthy:
            self._expire_pending()
            if not self._pending:
                self._schedule_expiry()
                break
            job = max(self._pending, key=lambda w: (w.priority, -w.id))
            self._pending.remove(job)
            self._active = job
            self._schedule_expiry()
            job.started = time.monotonic()
            try:
                self._publish(job, "started")
                await self._execute(job)
                self._finish(job, "succeeded", "completed")
            except _Exit as end:
                self._finish(job, end.status, end.reason)
            except asyncio.CancelledError:
                self._finish(job, "cancelled", "worker_cancelled")
                self._clear("worker_cancelled")
                raise
            except Exception:
                # An adapter exception may contain private world data.
                self._finish(job, "failed", "adapter_error")
            finally:
                self._active = None
            if self._poisoned:
                self._clear("adapter_quarantined")
                self._signal.set()

    @staticmethod
    def _live(job):
        if job.stop.is_set():
            raise _Exit("cancelled", job.reason)
        if time.monotonic() >= job.deadline:
            raise _Exit("expired", "lifetime")

    def _frame(self, job, *, terminal=False):
        self._live(job)
        frame = self.environment.read()
        if (frame.boundary[:2] != job.origin.boundary[:2] or frame.sequence < max(job.origin.sequence, job.last_sequence)
                or frame.generation != job.origin.generation and frame.status == "playing"):
            raise _Exit("cancelled", "generation_changed")
        job.last_sequence = frame.sequence
        if frame.status == "truncated":
            raise _Exit("cancelled", "truncated")
        if frame.status == "terminated" and not terminal:
            raise _Exit("cancelled", "episode_ended")
        return frame

    async def _execute(self, job):
        frame = self._frame(job)
        script = job.recipe
        if not meets(frame, script.prerequisite):
            raise _Exit("blocked", "prerequisite")
        if script.goal and meets(frame, script.goal):
            raise _Exit("succeeded", "already_met")
        for index, step in enumerate(script.steps):
            job.index = index
            frame = self._frame(job)
            if isinstance(step, Wait):
                self._publish(job, "waiting", step.reason)
                await self._guarded(job, lambda _: self._condition(job, step),
                                    step.timeout, waiting=True)
                self._publish(job, "awakened", step.reason)
            elif meets(frame, step.when):
                await self._call(job, step)
            else:
                job.skipped += 1
                self._publish(job, "skipped", "condition")
            frame = self._frame(job, terminal=True)
            self._check_goal(job, frame)
        if script.goal:
            raise _Exit("blocked", "goal_unmet")
        if job.skipped == len(script.steps):
            raise _Exit("blocked", "no_applicable_step")

    @staticmethod
    def _check_goal(job, frame):
        if job.recipe.goal and meets(frame, job.recipe.goal):
            raise _Exit("succeeded", "goal_confirmed")

    def _entry_frame(self, job):
        # The first operation starts on a later event-loop turn. Its
        # admission gate need not survive the script's own subsequent work.
        frame = self._frame(job)
        if not job.index and not job.calls and not meets(frame, job.recipe.prerequisite):
            raise _Exit("blocked", "prerequisite")
        self._check_goal(job, frame)
        return frame

    async def _condition(self, job, step):
        frame = self._entry_frame(job)
        while not meets(frame, step.until):
            newer = await self.environment.wait_newer(frame)
            prior = frame
            frame = self._frame(job, terminal=True)
            if (newer.sequence > frame.sequence
                    or frame.boundary == prior.boundary and frame.sequence <= prior.sequence):
                raise _Exit("failed", "non_advancing_observation")
            self._check_goal(job, frame)
            if frame.status == "terminated" and not meets(frame, step.until):
                raise _Exit("cancelled", "episode_ended")

    async def _call(self, job, step: Call):
        limit = time.monotonic() + step.timeout
        for index in range(step.attempts + int(step.fallback is not None)):
            fallback = index == step.attempts
            action = (step.fallback if fallback else step.action).operation()

            async def dispatch(progress):
                # Re-read *inside* the operation task. Its first turn can be
                # later than another owner's update or a successful fallback
                # elsewhere. Use this same frame to validate the receipt.
                frame = self._entry_frame(job)
                if not meets(frame, step.when):
                    raise _Exit("blocked", "precondition_changed")
                if fallback:
                    job.fallbacks += 1
                    self._publish(job, "fallback", action.name)
                elif index:
                    job.retries += 1
                    self._publish(job, "retry", action.name)
                if action.name not in frame.legal:
                    return frame, Effect(False, "unavailable", frame.sequence, retryable=True)
                self.environment.validate(action)
                self._publish(job, "dispatch", action.name)
                job.calls += 1
                return frame, await self.environment.dispatch(action, frame, progress)

            frame, effect = await self._guarded(job, dispatch, limit - time.monotonic(), stall=step.stall)
            if not isinstance(effect, Effect):
                raise _Exit("failed", "invalid_receipt")
            after = self._frame(job, terminal=True)
            if effect.sequence < frame.sequence or effect.sequence > after.sequence:
                raise _Exit("failed", "invalid_sequence")
            if effect.confirmed:
                if effect.sequence == frame.sequence:
                    raise _Exit("failed", "missing_readback")
                if not meets(after, step.expect):
                    raise _Exit("blocked", "postcondition_failed")
                job.confirmed += 1
                self._publish(job, "confirmed", effect.code)
                return
            self._publish(job, "rejected", effect.code)
            if not effect.retryable:
                raise _Exit("failed", effect.code)
            if not fallback and index + 1 < step.attempts:
                async def backoff(_):
                    await asyncio.sleep(step.retry_delay)
                await self._guarded(job, backoff, limit - time.monotonic(), waiting=True)
        raise _Exit("blocked", effect.code)

    async def _guarded(self, job, run, timeout, *, stall=math.inf, waiting=False):
        """One revocable operation. Unrelated observations never reset its stall timer."""
        start = last = time.monotonic()
        deadline = min(job.deadline, start + timeout)
        if start >= deadline:
            raise _Exit("expired", "step_deadline")
        high = 0.0
        live = True

        def progress(value):
            nonlocal last, high
            if (live and not job.stop.is_set() and type(value) in (int, float)
                    and 0 <= value <= 1 and value > high):
                now = time.monotonic()
                # A late callback can win the event-loop race against the
                # watchdog, especially after a blocking adapter call.
                if now < deadline and now < last + stall:
                    high, last = float(value), now
                    self._publish(job, "progress", progress=high)

        def check():
            self._live(job)
            now = time.monotonic()
            if now >= deadline:
                raise _Exit("expired", "step_deadline")
            if now >= last + stall:
                raise _Exit("blocked", "no_progress")
            return now

        async def enter():
            # Cancellation or expiry can win between create_task and the
            # first turn of this coroutine, before any adapter code runs.
            check()
            return await run(progress)

        operation = asyncio.create_task(enter())
        stopped = asyncio.create_task(job.stop.wait())
        try:
            while True:
                now = check()
                if operation.done():
                    if operation.cancelled():
                        raise _Exit("cancelled", "operation_cancelled")
                    return operation.result()
                await asyncio.wait((operation, stopped), return_when=asyncio.FIRST_COMPLETED,
                                   timeout=min(deadline, last + stall) - now)
        finally:
            live = False
            stopped.cancel()
            operation.cancel()
            done, pending = await asyncio.wait((operation, stopped), timeout=self._drain)
            for task in done:
                if not task.cancelled():
                    task.exception()
            for task in pending:
                task.add_done_callback(lambda t: None if t.cancelled() else t.exception())
            elapsed = time.monotonic() - start
            if waiting:
                job.waiting += elapsed
            else:
                job.acting += elapsed
            if pending:
                self._poisoned = True
                raise _Exit("failed", "cleanup_timeout")
