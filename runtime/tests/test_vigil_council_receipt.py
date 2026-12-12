import asyncio

import pytest

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import duties, pb
from actor_vigil.actions import Action, changed
from actor_vigil.play import View
from vigil_cases import acknowledge, connection, observe


def phase(seq, name, own=False, seat=1, day=1, epoch=1, out=False):
    stamp = pb.Stamp(phase=name, revision=seq, round=epoch, day=day)
    return View(seq, pb.WatchObservation(stamp=stamp, out=out), pb.WorkObservation(stamp=stamp),
                pb.NearbyObservation(stamp=stamp), pb.CouncilObservation(stamp=stamp, self=seat, called_by_self=own))


@pytest.mark.parametrize("name", ["ringing", "discussion", "voting", "verdict"])
def test_owner_credit_survives_delayed_council_snapshot(name):
    action = Action(operation="ring")
    before = phase(4, "day")
    assert changed(action, before, phase(5, name, True))
    assert not changed(action, before, phase(5, name))


@pytest.mark.parametrize("wrong", [
    phase(4, "ringing", True), phase(5, "day", True), phase(5, "night", True),
    phase(5, "ringing", True, epoch=2), phase(5, "discussion", True, day=2),
    phase(5, "discussion", True, seat=0), phase(5, "ringing", True, out=True),
    phase(5, "patrol_ringing", True), phase(5, "patrol_briefing", True), phase(5, "ended", True),
])
def test_unrelated_or_impossible_receipt_cannot_complete_a_bell_command(wrong):
    assert not changed(Action(operation="ring"), phase(4, "day"), wrong)


@pytest.fixture
async def guest(registry):
    client = await connection(registry)
    try:
        async with asyncio.timeout(3):
            yield client
    finally:
        client.close()


async def ready(guest):
    await observe(guest, clock=.65, available=[pb.ACTION_KIND_RING], bell_open=True)


@pytest.mark.parametrize("own", [True, False])
async def test_raw_skill_distinguishes_a_competing_caller_immediately(guest, own):
    await ready(guest)
    scheduler = SkillScheduler(guest, SkillRegistry.discover())
    attempt = asyncio.create_task(scheduler.run("vigil.interact", dict(operation="ring")))
    assert (await acknowledge(guest)).kind == pb.ACTION_KIND_RING
    await observe(guest, "ringing", council={"self": 5, "called_by_self": own})
    result = await asyncio.wait_for(attempt, .6)
    assert result.commands_sent == 1 and (result.status == "succeeded") == own
    assert result.reason == ("" if own else "unconfirmed_call")
    assert duties.read(guest).facts["called_by_self"] == own

@pytest.mark.parametrize("own", [True, False])
async def test_a_phase_change_preserves_only_the_actual_callers_outcome(guest, own):
    await ready(guest)
    records = []
    driver = duties.director(guest, convene=True, record=records.append)
    watch = asyncio.create_task(driver.run(seconds=2., limit=1))
    assert (await acknowledge(guest)).kind == pb.ACTION_KIND_RING
    await observe(guest, "ringing", council={"self": 5, "called_by_self": own})
    activity = await watch
    assert activity.observed_transitions["convene"] == int(own)
    assert records[0].observed_transition == own
    assert records[0].result.status == "cancelled"
    assert activity.confirmed == 0 and activity.operations == 1
