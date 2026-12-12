"""The transport receipt and a consequent observation are different signals."""
import asyncio
import time

import pytest

from actor.core.v1 import actor_pb2 as core
from actor_runtime.skills import (
    ActorSkill, CapabilityRequirement, SkillDefinition, SkillError, SkillModel,
    SkillRegistry, SkillScheduler,
)
from actor_standard import LOCOMOTION, TRANSFORM, Locomotion2DCommand, Transform2DObservation
from conftest import envelope, message


class Empty(SkillModel):
    pass


class Probe(ActorSkill):
    def __init__(self, duration):
        self.duration = duration
        self.dispatched = asyncio.Event()
        self.waiting = asyncio.Event()
        self.done = False

    async def execute(self, context, arguments):
        self.context = context
        before = context.observation_entry(TRANSFORM, Transform2DObservation)
        self.number = context.command(LOCOMOTION, Locomotion2DCommand(desired_move_x=1), ttl_ms=1000)
        self.dispatched.set()
        receipt = await context.wait_command(self.number, timeout_seconds=self.duration)
        if receipt.status != core.COMMAND_STATUS_ACCEPTED:
            raise SkillError("receipt_failed", "Dispatch failed")
        receipt.status = core.COMMAND_STATUS_REJECTED
        self.waiting.set()
        after = await context.wait_observation(TRANSFORM, Transform2DObservation,
            after_sequence=before.sequence, timeout_seconds=self.duration)
        if after.payload.x <= before.payload.x:
            raise SkillError("no_progress", "No authoritative movement")
        after.payload.x = 0
        return Empty()

    async def cleanup(self, context):
        self.done = True


async def frame(session, x, owner="actor-1"):
    seq = session.last_received_sequence + 1
    await session.accept(message(seq, observation=core.ObservationFrame(revision=seq,
        observations=[envelope(TRANSFORM, "actor.standard", Transform2DObservation(x=x), entity=owner)])))


async def receipt(session, command, status=core.COMMAND_STATUS_ACCEPTED):
    await session.accept(message(session.last_received_sequence + 1,
        command_result=core.CommandResult(command_id=command, status=status)))


async def start(session, duration=1):
    await frame(session, 1)
    skill, registry = Probe(duration), SkillRegistry()
    registry.register(SkillDefinition("test.signals", "1.0.0", "Wait for a reply and movement",
        Empty, Empty, lambda: skill, (
            CapabilityRequirement(LOCOMOTION, Locomotion2DCommand, "command"),
            CapabilityRequirement(TRANSFORM, Transform2DObservation, "observation")),
        (LOCOMOTION,), timeout_seconds=3))
    engine = SkillScheduler(session, registry)
    task = asyncio.create_task(engine.run("test.signals", {}))
    await asyncio.wait_for(skill.dispatched.wait(), 1)
    async with asyncio.timeout(1):
        async for outgoing in session.outgoing():
            if outgoing.HasField("command"):
                assert outgoing.command.command_id == skill.number
                break
    return engine, skill, task


@pytest.mark.parametrize("early", [True, False])
async def test_receipt_and_effect_in_either_order(session, early):
    _, skill, task = await start(session)
    if early:
        await frame(session, 3)
    await receipt(session, skill.number)
    await asyncio.wait_for(skill.waiting.wait(), 1)
    if not early:
        await frame(session, 6, "another")
        await asyncio.sleep(.005)
        assert not task.done()
        await frame(session, 3)
    assert (await task).status == "succeeded"
    assert session.command_results[-1].status == core.COMMAND_STATUS_ACCEPTED
    assert session.world.latest(Transform2DObservation).x == 3
    with pytest.raises(SkillError, match="command_ownership_lost"):
        await skill.context.wait_command(skill.number)


async def test_mismatched_late_and_unissued_receipts_cannot_take_effect(session):
    await receipt(session, 1)
    _, skill, task = await start(session)
    await receipt(session, skill.number + 1)
    await asyncio.sleep(.005)
    assert not skill.waiting.is_set()
    session.pending_commands[skill.number] = (time.monotonic() - .1, time.monotonic() - .5)
    await receipt(session, skill.number)
    assert (await task).reason == "receipt_failed"
    assert (await session._wait_receipt(skill.number)).status == core.COMMAND_STATUS_TIMED_OUT


@pytest.mark.parametrize("phase", ["command", "observation"])
@pytest.mark.parametrize("outcome", ["timeout", "cancel", "close"])
async def test_bounded_wait_cancellation_disconnect_and_expiry(session, phase, outcome):
    engine, skill, task = await start(session, .05 if outcome == "timeout" else 1)
    if phase == "observation":
        await receipt(session, skill.number)
        await asyncio.wait_for(skill.waiting.wait(), 1)
    if outcome == "cancel":
        await engine.cancel()
    elif outcome == "close":
        session.close()
    result = await asyncio.wait_for(task, .6)
    assert skill.done
    assert result.status == {"cancel": "cancelled", "close": "failed", "timeout": "timed_out"}[outcome]
    if outcome == "timeout":
        assert result.reason == f"{phase}_timeout"


async def test_wait_capability_scope_and_validation(session):
    engine, skill, task = await start(session)
    ctx = skill.context
    for number in (True, -1, skill.number + 1):
        with pytest.raises(SkillError, match="command_access_denied"):
            await ctx.wait_command(number)
    for seconds in (float("inf"), float("nan"), 0, False, 3601):
        with pytest.raises(SkillError, match="invalid_duration"):
            await ctx.wait_command(skill.number, timeout_seconds=seconds)
    with pytest.raises(SkillError, match="invalid_sequence"):
        await ctx.wait_observation(TRANSFORM, Transform2DObservation, after_sequence=-1)
    with pytest.raises(SkillError, match="capability_access_denied"):
        await ctx.wait_observation("other", Transform2DObservation, after_sequence=1)
    await engine.cancel()
    await task
