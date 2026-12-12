"""Exercise one adapter against a quiet, disposable integration fixture."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
import inspect

from .port import Effect, Environment, Frame, Operation


class ContractError(AssertionError):
    """A named port invariant failed. No player data is copied into the message."""


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Successful readback diagnostics with no owner, state or command arguments."""
    revisions: int
    duration_ticks: int
    progress_signals: int
    progress_regressions: int
    writes: int | None


def require(value, message):
    if not value:
        raise ContractError(message)


def sync(fn, *args):
    result = fn(*args)
    if inspect.isawaitable(result):
        if inspect.iscoroutine(result):
            result.close()
        raise ContractError("Expected a synchronous callback")
    return result


async def check_environment(env: Environment, action: Operation, *, invalid: Operation,
                            verify: Callable[[Frame, Frame, Effect], bool],
                            writes: Callable[[], int] | None = None, timeout: float = 2.) -> CheckResult:
    """Check a single deterministic transition, including two observation races.

    Use a fresh fixture with no independent ticks or command producers. This
    issues real dispatch requests to the supplied object. Do not use a live
    account. Supply a syntactically invalid operation for this game, a
    domain-specific effect check, and optionally a count of actuator writes.
    The adapter must yield to the loop and cooperate with cancellation.
    """
    if (not isinstance(env, Environment) or not all(isinstance(op, Operation) for op in (action, invalid))
            or action is invalid or not callable(verify) or writes is not None and not callable(writes)
            or type(timeout) not in (float, int) or not 0 < timeout <= 300):
        raise ValueError("Supply a port, two distinct operations, a verifier and a bounded timeout")

    def read():
        f = sync(env.read)
        require(isinstance(f, Frame), "read() must return a Frame")
        return f

    def count():
        if writes is None:
            return None
        n = sync(writes)
        require(type(n) is int and n >= 0, "Expected a nonnegative actuator count")
        return n

    def unchanged(label):
        require(read() == before and count() == initial, label + " changed the fixture")

    def newer(f, after):
        require(isinstance(f, Frame) and f.boundary[:2] == before.boundary[:2]
                and before.sequence < f.sequence <= after.sequence,
                "wait_newer() returned an unrelated or non-advancing frame")
        if f.sequence == after.sequence:
            require(f == after, "wait_newer() disagreed with read() at the same sequence")

    signals = regressions = 0
    high = 0.

    def progress(value):
        nonlocal signals, regressions, high
        require(type(value) in (int, float) and 0 <= value <= 1, "Progress must be a fraction")
        signals += 1
        regressions += value < high
        high = max(value, high)

    before = read()
    initial = count()
    require(before.status == "playing" and action.name in before.legal, "Action must be legal in the fixture")
    unchanged("read()")
    require(sync(env.validate, action) is None, "validate() must return None for the valid operation")
    try:
        sync(env.validate, invalid)
    except ValueError:
        pass
    else:
        raise ContractError("validate() accepted an invalid operation")
    unchanged("validate()")

    limit = asyncio.timeout(timeout)
    tasks = []
    try:
        async with limit:
            for field in ("owner", "episode", "generation", "sequence"):
                other = "probe.other" if getattr(before, field) != "probe.other" else "probe"
                bad = replace(before, **{field: before.sequence + 1 if field == "sequence" else other})
                refused = await env.dispatch(action, bad, progress)
                require(isinstance(refused, Effect) and not refused.confirmed and refused.sequence == before.sequence,
                        f"dispatch() did not reject a different {field}")
                unchanged(f"Rejecting {field}")
            require(not signals, "Work was reported for a rejected boundary")

            # A cancelled observation must leave the remaining subscribers live.
            for _ in range(3):
                tasks.append(asyncio.create_task(env.wait_newer(before)))
            await asyncio.sleep(0)
            require(not any(t.done() for t in tasks), "wait_newer() did not wait on an unchanged frame")
            tasks[0].cancel()
            await asyncio.gather(tasks[0], return_exceptions=True)
            require(tasks[0].cancelled(), "wait_newer() swallowed cancellation")
            unchanged("Waiting for an observation")

            effect = await env.dispatch(action, before, progress)
            after = read()
            require(isinstance(effect, Effect) and effect.confirmed and after.status != "truncated"
                    and after.boundary[:2] == before.boundary[:2]
                    and before.sequence < effect.sequence <= after.sequence,
                    "Missing fresh effect from this owner and episode")
            require(sync(verify, before, after, effect) is True, "Game-specific effect did not hold")
            for value in await asyncio.gather(*tasks[1:], return_exceptions=True):
                require(not isinstance(value, BaseException), "An observer failed or shared cancellation")
                newer(value, after)
            # A late subscriber must not miss a frame published during dispatch.
            newer(await env.wait_newer(before), after)
            final = count()
            require(read() == after, "Fixture changed after dispatch")
            if writes is not None:
                require(final > initial, "No actuator write for a confirmed operation")
    except TimeoutError:
        if not limit.expired():
            raise
        raise ContractError("Adapter check exceeded its deadline") from None
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    require(not limit.expired(), "Adapter ignored its deadline")
    return CheckResult(after.sequence - before.sequence, effect.duration_ticks, signals, regressions,
                       final - initial if writes is not None else None)
