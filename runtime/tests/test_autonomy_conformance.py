"""Port checks on disposable adapters, including missed events and bad acknowledgements."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, replace
from pathlib import Path
import runpy

import pytest

from actor_autonomy import Effect, Operation
from actor_autonomy.conformance import ContractError, check_environment


EXAMPLE = Path(__file__).resolve().parents[2] / "examples/autonomy/garden.py"
Garden = runpy.run_path(str(EXAMPLE))["Garden"]
GOOD = Operation("fill", {"cups": 1})
BAD = Operation("fill", {"cups": 3})


async def exercise(env, **kwargs):
    defaults = dict(invalid=BAD, writes=lambda: env.writes, timeout=1.,
                    verify=lambda old, new, receipt: new.facts["water"] == 1)
    return await check_environment(env, GOOD, **{**defaults, **kwargs})


async def test_garden_port_without_engine_and_example_job(capsys):
    sample = await exercise(Garden())
    assert asdict(sample) == dict(revisions=1, duration_ticks=1, progress_signals=1,
                                  progress_regressions=0, writes=1)
    await runpy.run_path(str(EXAMPLE))["main"]()
    assert "3 confirmed actions, 2 plots watered" in capsys.readouterr().out
    # True compares equal to 1 as a Python integer. An adapter still has
    # to check the exact game argument type.
    await exercise(Garden(), invalid=Operation("fill", {"cups": True}))


@pytest.mark.parametrize("bad", [0, -1, 301, False, float("nan"), float("inf"), "5"])
async def test_deadline_bounds(bad):
    with pytest.raises(ValueError):
        await exercise(Garden(), timeout=bad)


async def test_invalid_arguments_in_future_unlocked_actions_are_checked_at_admission():
    with pytest.raises(ContractError, match="invalid operation"):
        await exercise(Garden(), invalid=Operation("water"))
    with pytest.raises(ContractError, match="must be legal"):
        await check_environment(Garden(), Operation("water"), invalid=BAD, verify=lambda *_: True)


@pytest.mark.parametrize("fault", ["owner", "episode", "generation", "sequence"])
async def test_each_boundary_rejection_is_independent(fault):
    class Reckless(Garden):
        async def dispatch(self, operation, expected, progress):
            if getattr(expected, fault) != getattr(self.read(), fault):
                return Effect(True, "made_up", expected.sequence)
            return await super().dispatch(operation, expected, progress)
    with pytest.raises(ContractError, match=fault):
        await exercise(Reckless())


@pytest.mark.parametrize("where", ["validation", "rejected"])
async def test_unobserved_writes_are_detected(where):
    class Leaky(Garden):
        def validate(self, action):
            if where == "validation":
                self.writes += 1
            return super().validate(action)

        async def dispatch(self, action, expected, progress):
            self.writes += 1
            return await super().dispatch(action, expected, progress)
    with pytest.raises(ContractError, match="changed the fixture"):
        await exercise(Leaky())


@pytest.mark.parametrize(("fault", "message"), [("old", "fresh effect"), ("future", "fresh effect"),
                                                ("echo", "fraction"), ("bad", "fraction"),
                                                ("drift", "same sequence")])
async def test_progress_and_state_are_bound_to_visible_evidence(fault, message):
    class Bogus(Garden):
        def __init__(self):
            super().__init__()
            self.wait_newer = self.wait

        async def wait(self, previous):
            value = await self.stream.wait_newer(previous)
            return replace(value, facts={"water": 200}) if fault == "drift" else value

        async def dispatch(self, action, expected, progress):
            receipt = await super().dispatch(action, expected, progress)
            if receipt.confirmed:
                if fault in ("old", "future"):
                    return replace(receipt, sequence=0 if fault == "old" else 2)
                if fault in ("echo", "bad"):
                    progress(True if fault == "echo" else float("nan"))
            return receipt

    with pytest.raises(ContractError, match=message):
        await exercise(Bogus())


async def test_application_must_verify_a_real_effect_synchronously():
    async def oracle(*_):
        return True
    for fn, reason in ((oracle, "synchronous"), (lambda *_: False, "Game-specific")):
        with pytest.raises(ContractError, match=reason):
            await exercise(Garden(), verify=fn)


@pytest.mark.parametrize("mode", ["early", "late", "hang", "swallow"])
async def test_waiter_cancellation_and_timeouts_drain_all_tasks(mode):
    g = Garden()
    pending = set()

    async def broken(frame):
        pending.add(asyncio.current_task())
        try:
            if mode == "early":
                return frame
            if mode == "late" and g.read() != frame:
                return frame
            if mode == "hang":
                await asyncio.Event().wait()
            return await g.stream.wait_newer(frame)
        except asyncio.CancelledError:
            if mode == "swallow":
                return g.read()
            raise
        finally:
            pending.remove(asyncio.current_task())

    g.wait_newer = broken
    with pytest.raises(ContractError):
        await exercise(g, timeout=.1)
    assert not pending


async def test_regressions_are_counted_and_never_confused_with_missing_effects():
    class Walking(Garden):
        async def dispatch(self, operation, expected, progress):
            if expected == self.read():
                progress(.5)
                progress(.25)
            return await super().dispatch(operation, expected, progress)
    measured = await exercise(Walking())
    assert measured.progress_regressions == 1 and measured.progress_signals == 3


async def test_external_cancellation_propagates_to_a_blocked_dispatch():
    started = asyncio.Event()
    closed = asyncio.Event()

    class Blocked(Garden):
        async def dispatch(self, operation, expected, progress):
            if expected != self.read():
                return await super().dispatch(operation, expected, progress)
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()

    task = asyncio.create_task(exercise(Blocked()))
    await asyncio.wait_for(started.wait(), .5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()
