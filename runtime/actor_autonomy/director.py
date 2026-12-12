"""Adaptive goal selection above the queue. One owner, one foreground job.

Local control never waits on the advisory provider. An optional inference
task may rank the next opportunities while the current job is executing.
"""
from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
import math
import time

from .jobs import JobQueue, Result, meets
from .port import Environment, Frame, identifier
from .recipes import Call, Check, Recipe, Wait


@dataclass(frozen=True)
class Goal:
    recipe: Recipe
    utility: float
    priority: int = 10
    cooldown: float = 0.
    incident: str | None = None
    # A completed subtask can enable a more valuable next action before
    # its own receipt arrives. Do not raise its rank in the initial choice.
    interrupt_floor: int | None = None
    # Opt in only when the entry conditions describe a continuing need.
    # A start condition such as enough coins can expire during success.
    watch_prerequisite: bool = False
    # A single host-defined objective can cause its own phase to end.
    # Observe the named effect separately. The old job remains cancelled.
    transition: tuple[Check, ...] = ()

    def __post_init__(self):
        if (not isinstance(self.recipe, Recipe) or type(self.priority) is not int or not 0 <= self.priority <= 100
                or type(self.utility) not in (int, float) or not math.isfinite(self.utility)
                or type(self.cooldown) not in (float, int) or not 0 <= self.cooldown <= 600):
            raise ValueError("Invalid objective")
        if self.incident is not None:
            identifier(self.incident)
        if self.interrupt_floor is not None and (type(self.interrupt_floor) is not int
                                                  or not self.priority <= self.interrupt_floor <= 100):
            raise ValueError("Interruption floor must be between goal priority and 100")
        if type(self.watch_prerequisite) is not bool or self.watch_prerequisite and not self.recipe.prerequisite:
            raise ValueError("Watching a goal requires a boolean flag and a nonempty prerequisite")
        if type(self.transition) is not tuple or len(self.transition) > 8 or any(
                not isinstance(c, Check) for c in self.transition):
            raise ValueError("Provide at most eight transition checks")
        if self.transition:
            steps = self.recipe.steps
            if (len(steps) != 1 or not isinstance(steps[0], Call) or steps[0].attempts != 1
                    or steps[0].fallback or self.recipe.goal or steps[0].expect):
                raise ValueError("Only single calls without retries or other postconditions can track a transition")

    def observed_transition(self, before: Frame, result: Result, after: Frame) -> bool:
        """Match new, owner-local evidence after revocation. Never run another step."""
        return bool(self.transition and result.recipe == self.name and result.calls == 1
                    and result.status == "cancelled" and not result.confirmed
                    and result.reason in ("cancelled", "generation_changed", "operation_cancelled")
                    and before.status == after.status == "playing" and after.sequence > before.sequence
                    and after.boundary[:2] == before.boundary[:2] and after.generation != before.generation
                    and not meets(before, self.transition) and meets(after, self.transition))

    @property
    def name(self):
        return self.recipe.name

    @property
    def key(self):
        """Keep retry safety local to a stable, independently observed incident."""
        return self.name, self.incident

    def feasible(self, f: Frame):
        r = self.recipe
        if not meets(f, r.prerequisite) or r.goal and meets(f, r.goal):
            return False
        for step in r.steps:
            if isinstance(step, Wait):
                if not meets(f, step.until):
                    return True
            elif meets(f, step.when):
                return step.action.name in f.legal or (step.fallback is not None and step.fallback.name in f.legal)
        return False


@dataclass(frozen=True)
class Agenda:
    goals: tuple[Goal, ...]
    wait_reason: str
    reconsider: float = 3.

    def __post_init__(self):
        identifier(self.wait_reason)
        if (type(self.goals) is not tuple or len(self.goals) > 64 or not all(isinstance(g, Goal) for g in self.goals)
                or len({g.name for g in self.goals}) != len(self.goals)
                or type(self.reconsider) not in (int, float) or not .01 <= self.reconsider <= 120):
            raise ValueError("Use a bounded unique set of opportunities and a wake deadline")


@dataclass(frozen=True)
class Decision:
    """Private handoff to the owner's recorder. No automatic persistence."""
    before: Frame
    candidates: tuple[str, ...]
    choice: str
    source: str
    result: Result
    after: Frame
    # Job ID within this queue. It links a fresh decision for the same
    # incident to the previous cancellation, never to an old command.
    renews: int | None = None
    can_renew: bool = False
    incident: str | None = None
    segment: int = 0
    observed_transition: bool = False


@dataclass(frozen=True)
class Pause:
    """What one owner knew at the start of an interval that ended normally."""
    before: Frame
    purpose: str
    cause: str
    wake: str
    seconds: float


@dataclass
class Activity:
    reason: str = ""
    outcome: str | None = None
    elapsed: float = 0.
    acting: float = 0.
    waiting: float = 0.
    jobs: int = 0
    operations: int = 0
    confirmed: int = 0
    preemptions: int = 0
    planner: Counter = field(default_factory=Counter)
    selected: Counter = field(default_factory=Counter)
    stops: Counter = field(default_factory=Counter)
    waits: Counter = field(default_factory=Counter)
    # Independent of the adapter's reason for pausing. Each second of
    # waiting has one cause. Several retired goals may overlap in time.
    pause_causes: Counter = field(default_factory=Counter)
    retired_goals: Counter = field(default_factory=Counter)
    longest_rest: float = 0.
    renewable_stops: int = 0
    replanned: int = 0
    replanned_ok: int = 0
    invalidations: int = 0
    observed_transitions: Counter = field(default_factory=Counter)
    # Rest intervals only. In-job waits are already accounted for by
    # pause_causes["recipe"]. Store totals, never frames or action arguments.
    _rest_groups: dict[str, dict[str, dict[str, tuple[int, float]]]] = field(
        default_factory=dict, init=False, repr=False)

    def _record_rest(self, purpose: str, cause: str, wake: str, duration: float):
        self.waiting += duration
        self.waits[purpose] += duration
        self.pause_causes[cause] += duration
        events = self._rest_groups.setdefault(purpose, {}).setdefault(cause, {})
        count, seconds = events.get(wake, (0, 0.))
        events[wake] = count + 1, seconds + duration

    def rest_summary(self) -> list[dict]:
        """Return detached aggregates of why the controller paused and what woke it."""
        return [{"purpose": p, "cause": c, "wake": w, "count": n, "seconds": t}
                for p, causes in sorted(self._rest_groups.items()) for c, events in sorted(causes.items())
                for w, (n, t) in sorted(events.items())]

    @property
    def overhead(self):
        return max(0., self.elapsed - self.acting - self.waiting)


@dataclass(frozen=True)
class Advice:
    select: Callable[[Frame, tuple[str, ...]], Awaitable[str | None]]
    budget: int
    timeout: float = 10.
    lifetime: float = 20.
    min_interval: float = 1.

    def __post_init__(self):
        if (not callable(self.select) or type(self.budget) is not int or not 1 <= self.budget <= 256
                or not 0 < self.timeout <= 300 or not 0 < self.lifetime <= 600
                or not 0 <= self.min_interval <= 600):
            raise ValueError("Invalid advisory budget")


def _drain(future):
    if not future.cancelled():
        future.exception()


class Director:
    """Control one episode, including long deliberate waits and urgent changes.

    The adapter supplies a cheap wake key for meaningful observations and a
    priority threshold for emergencies. The scorer may abstain. Advice can
    select only an originally proposed, still available top-priority goal.
    """
    def __init__(self, env: Environment, agenda: Callable[[Frame], Agenda], *,
                 wake: Callable[[Frame], object] = lambda f: (f.facts, f.legal),
                 urgency: Callable[[Frame], int] = lambda f: 0,
                 select: Callable[[Frame, tuple[str, ...]], str | None] | None = None,
                 advice: Advice | None = None,
                 renewable: tuple[str, ...] = (),
                 record: Callable[[Decision], None] | None = None,
                 record_pause: Callable[[Pause], None] | None = None):
        if type(renewable) is not tuple or len(renewable) > 128:
            raise ValueError("Supply a bounded tuple of idempotent operation names")
        self.renewable = frozenset(identifier(n) for n in renewable)
        self.env, self.agenda, self.wake, self.urgency = env, agenda, wake, urgency
        self.select, self.advice, self.record = select, advice, record
        self.record_pause = record_pause
        self.activity = Activity()
        self._started = False
        self._request = None
        self._retiring: asyncio.Task | None = None
        self._last_request = -math.inf
        self._disabled = False
        self._failures = Counter()
        self._until = {}
        self._interrupted = {}
        self._rest_seconds = 0.

    def _cancel_advice(self, reason):
        if self._request is None:
            return
        task, *_ = self._request
        self._request = None
        self.activity.planner[reason] += 1
        if task.done():
            return
        if not task.cancelling():
            task.cancel()

        # Advice owns only an immutable frame. Its cleanup excludes the
        # next request to the provider, never the actuator in a new phase.
        async def retire():
            _, pending = await asyncio.wait((task,), timeout=.2)
            if pending:
                self._disabled = True
                self.activity.planner["quarantined"] += 1

        self._retiring = asyncio.create_task(retire(), name="actor-retire-advice")

    def _preference(self, frame, goals):
        if self._request is None:
            return None
        task, boundary, offered = self._request
        age = time.monotonic() - self._last_request
        if frame.boundary != boundary or age >= self.advice.lifetime:
            self._cancel_advice("stale")
            return None
        if not task.done():
            if age >= self.advice.timeout:
                self._cancel_advice("timeout")
            return None
        self._request = None
        try:
            choice = task.result()
        except (TimeoutError, asyncio.CancelledError):
            self.activity.planner["timeout"] += 1
        except Exception:
            self.activity.planner["error"] += 1
        else:
            if type(choice) is str and any(g.name == choice and g.key in offered for g in goals):
                self.activity.planner["accepted"] += 1
                return choice
            self.activity.planner["abstained" if choice is None else "unavailable"] += 1
        return None

    def _prefetch(self, frame, goals):
        spec = self.advice
        if (not spec or self._request is not None or self._disabled or len(goals) < 2
                or self._retiring is not None and not self._retiring.done()
                or self.activity.planner["requested"] >= spec.budget
                or time.monotonic() - self._last_request < spec.min_interval):
            return

        names = tuple(g.name for g in goals)
        self.activity.planner["requested"] += 1
        self._last_request = time.monotonic()
        deadline = self._last_request + spec.timeout

        async def compute():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            async with asyncio.timeout(remaining) as budget:
                answer = await spec.select(frame, names)
            # An adapter might absorb cancellation or block past the timer.
            if budget.expired() or time.monotonic() >= deadline:
                raise TimeoutError
            return answer

        task = asyncio.create_task(compute(), name="actor-next-goal")
        task.add_done_callback(_drain)
        self._request = task, frame.boundary, frozenset(g.key for g in goals)

    async def _change(self, initial, priority=None, guard=()):
        after = initial
        key = self.wake(initial) if priority is None else None
        last = self.urgency(initial) if priority is not None else 0
        while True:
            frame = await self.env.wait_newer(after)
            if frame.status != "playing" or frame.boundary != initial.boundary:
                return frame
            if frame.sequence <= after.sequence:
                raise ValueError("Adapter did not advance its observation")
            if guard and not meets(frame, guard):
                return frame
            if priority is None:
                if self.wake(frame) != key:
                    return frame
            else:
                current = self.urgency(frame)
                if current > max(priority, last):
                    return frame
                last = current
            after = frame

    async def _rest(self, frame, agenda, feasible):
        now = time.monotonic()
        delay = agenda.reconsider
        if not feasible:
            cause = "ineligible" if agenda.goals else "no_goal"
        else:
            # An unrelated old job cannot shorten an intentional pause.
            first = min(feasible, key=lambda goal: self._until[goal.key])
            ready = self._until[first.key]
            if ready <= now:
                return  # The earliest hold expired while evaluating this frame.
            if math.isfinite(ready):
                delay = min(delay, ready - now)
                cause = "backoff" if self._failures[first.key] else "cooldown"
            else:
                cause = "retired"
        wake = asyncio.timeout(delay)
        end = "error"
        try:
            async with wake:
                after = await self._change(frame)
                end = ("terminal" if after.status != "playing" else
                       "boundary" if after.boundary != frame.boundary else "signal")
        except TimeoutError:
            if not wake.expired():
                raise
            end = "timer"
        except asyncio.CancelledError:
            end = "cancelled"
            raise
        finally:
            duration = time.monotonic() - now
            self.activity._record_rest(agenda.wait_reason, cause, end, duration)
            if cause == "retired":
                for goal in feasible:
                    self.activity.retired_goals[goal.name] += duration
            self._rest_seconds += duration
            self.activity.longest_rest = max(self.activity.longest_rest, self._rest_seconds)
        # Do not run recorder code while propagating cancellation or a host
        # failure. Such intervals still appear in Activity.rest_summary().
        if self.record_pause is not None:
            self.record_pause(Pause(frame, agenda.wait_reason, cause, end, duration))

    async def _work(self, queue, frame, goal):
        ticket = queue.submit(goal.recipe, priority=goal.priority)
        done = asyncio.create_task(ticket.wait())
        threshold = goal.priority if goal.interrupt_floor is None else goal.interrupt_floor
        guard = goal.recipe.prerequisite if goal.watch_prerequisite else ()
        changed = asyncio.create_task(self._change(frame, threshold, guard))
        try:
            await asyncio.wait((done, changed), return_when=asyncio.FIRST_COMPLETED)
            if changed.done() and not done.done():
                event = changed.result()
                # Allow the terminal readback of the last effective action.
                if event.status == "terminated":
                    await asyncio.wait((done,), timeout=.15)
                if not done.done() and ticket.cancel():
                    self.activity.preemptions += 1
                    if (guard and event.status == "playing" and event.boundary == frame.boundary
                            and not meets(event, guard)):
                        self.activity.invalidations += 1
            return await asyncio.shield(done)
        except asyncio.CancelledError:
            ticket.cancel()
            result = await ticket.wait()
            self._account(goal, result)
            raise
        finally:
            changed.cancel()
            if not ticket.done:
                ticket.cancel()
            await asyncio.gather(done, changed, return_exceptions=True)

    def _account(self, goal, result):
        a = self.activity
        previous = self._interrupted.pop(goal.key, None)
        can_renew = self._renewable_interruption(goal, result)
        if previous is not None:
            a.replanned += 1
            a.replanned_ok += int(result.status == "succeeded" and result.confirmed > 0)
        if can_renew:
            a.renewable_stops += 1
            self._interrupted[goal.key] = result.job
        a.jobs += 1
        a.operations += result.calls
        a.confirmed += result.confirmed
        a.acting += result.acting
        a.waiting += result.waiting
        if result.waiting:
            a.pause_causes["recipe"] += result.waiting
        a.stops[result.reason] += 1
        if result.status == "succeeded" and (result.confirmed or result.waiting > 0):
            self._failures.pop(goal.key, None)
            delay = goal.cooldown
        elif (result.status == "blocked" and not result.confirmed and result.reason != "postcondition_failed"
              or can_renew):
            self._failures[goal.key] += 1
            delay = min(30., .25 * 2**min(7, self._failures[goal.key] - 1))
        else:
            # Partially executed or ambiguous work cannot be restarted in
            # this generation. A new task can still address the remaining need.
            delay = math.inf
        self._until[goal.key] = time.monotonic() + delay
        return previous, can_renew

    def _renewable_interruption(self, goal, result):
        # Only trusted host code can declare a repeatable intent. Re-evaluate
        # the goal from fresh facts after cleanup instead of replaying a call.
        steps = goal.recipe.steps
        return (result.status == "cancelled" and result.reason == "cancelled" and not result.confirmed
                and result.calls <= 1 and len(steps) == 1 and isinstance(steps[0], Call)
                and steps[0].action.name in self.renewable and steps[0].fallback is None
                and steps[0].attempts == 1)

    async def run(self, *, seconds=300., limit=256) -> Activity:
        if (self._started or type(limit) is not int or not 1 <= limit <= 4096
                or type(seconds) not in (int, float) or not 0 < seconds <= 7200):
            raise ValueError("Use one bounded run per owner and episode")
        self._started = True
        a = self.activity
        start = time.monotonic()
        origin = self.env.read().boundary
        generation = origin[2]
        segment = 0
        deadline = asyncio.timeout(seconds)
        try:
            async with JobQueue(self.env) as queue, deadline:
                while True:
                    frame = self.env.read()
                    if frame.boundary[:2] != origin[:2]:
                        a.reason = "owner_changed"
                        break
                    if frame.status != "playing":
                        a.reason, a.outcome = frame.status, frame.outcome
                        break
                    if a.jobs >= limit or not queue.healthy:
                        a.reason = "budget" if a.jobs >= limit else "quarantined"
                        break
                    if frame.generation != generation:
                        self._until.clear()
                        self._failures.clear()
                        self._interrupted.clear()
                        self._rest_seconds = 0.
                        generation = frame.generation
                        segment += 1
                        self._cancel_advice("stale")
                        continue
                    agenda = self.agenda(frame)
                    now = time.monotonic()
                    feasible = [g for g in agenda.goals if g.feasible(frame)]
                    candidates = [g for g in feasible if self._until.get(g.key, 0.) <= now]
                    if not candidates:
                        await self._rest(frame, agenda, feasible)
                        continue
                    priority = max(g.priority for g in candidates)
                    tier = sorted((g for g in candidates if g.priority == priority), key=lambda g: -g.utility)
                    names = tuple(g.name for g in tier)
                    preference = self._preference(frame, tier)
                    if self.env.read() != frame:
                        continue
                    source = "advice"
                    if not preference:
                        preference = self.select(frame, names) if self.select and len(names) > 1 else None
                        source = "local"
                    if type(preference) is not str or preference not in names:
                        preference = names[0]
                        source = "utility"
                    goal = tier[names.index(preference)]
                    self._rest_seconds = 0.
                    a.selected[source] += 1
                    self._prefetch(frame, tuple(g for g in tier if g.name != preference))
                    result = await self._work(queue, frame, goal)
                    previous, can_renew = self._account(goal, result)
                    if self.record is not None or goal.transition:
                        after = self.env.read()
                        observed = goal.observed_transition(frame, result, after)
                        if observed:
                            a.observed_transitions[goal.name] += 1
                        if self.record is not None:
                            self.record(Decision(frame, names, goal.name, source, result, after,
                                                 previous, can_renew, goal.incident, segment, observed))
        except TimeoutError:
            if not deadline.expired():
                raise
            a.reason = "timeout"
        finally:
            self._cancel_advice("closed")
            if self._retiring is not None:
                await asyncio.shield(self._retiring)
            a.elapsed = time.monotonic() - start
        return a
