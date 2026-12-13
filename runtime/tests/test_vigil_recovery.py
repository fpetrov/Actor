"""A stopped job can coincide with a new, healthy view of its owner."""
import asyncio
from dataclasses import replace

import pytest

from actor_research import recovery
from actor_vigil import duties, pb
from actor_vigil.actions import Action, changed
from actor_vigil.jobs import read_view
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    client = await connection(registry)
    try:
        async with asyncio.timeout(4):
            yield client
    finally:
        client.close()


async def sight(guest, *, phase="night", stock=2, hurt=True, bleeding=True, neighbour=True, **kw):
    person = dict(ref=5, at=dict(x=103, y=101), wounded=neighbour)
    bag = [dict(slot=2, item="Bandage", count=stock)] if stock else []
    await observe(guest, phase, nearby={"people": [person]}, inventory=bag, wounded=hurt,
                  bleeding=bleeding, available=[pb.ACTION_KIND_RESCUE], can_move=True, **kw)
    return read_view(guest)[1]


@pytest.mark.parametrize("outcome,expected", [
    ({}, True), (dict(stock=2), False), (dict(stock=0), False),
    (dict(bleeding=True, hurt=True, neighbour=False), False),
    (dict(hurt=True), False), (dict(bleeding=True), False), (dict(out=True), False),
    (dict(phase="day"), False), (dict(day=2), False), (dict(round=2), False),
    (dict(revision=1), False),
])
async def test_raw_readback_requires_personal_recovery_and_exactly_one_kit(guest, outcome, expected):
    before = await sight(guest)
    after = await sight(guest, **(dict(hurt=False, bleeding=False, stock=1) | outcome))
    assert changed(Action(operation="rescue"), before, after) is expected


async def test_neighbour_can_still_be_helped_when_not_bleeding(guest):
    before = await sight(guest, hurt=False, bleeding=False)
    after = await sight(guest, hurt=False, bleeding=False, stock=1, neighbour=False)
    assert changed(Action(operation="rescue"), before, after)


@pytest.mark.parametrize("role", ["villager", "werewolf", "vampire"])
@pytest.mark.parametrize("outcome,expected", [
    ({}, True), (dict(stock=2), False), (dict(stock=0), False), (dict(phase="day"), False),
    (dict(day=2), False), (dict(out=True), False), (dict(bleeding=True), False),
    (dict(revision=1), False),
])
async def test_a_cancelled_job_never_becomes_a_confirmed_operation(guest, role, outcome, expected):
    await sight(guest, role=role)
    records = []
    driver = duties.director(guest, record=records.append)
    watch = asyncio.create_task(driver.run(seconds=2., limit=1))
    assert (await acknowledge(guest)).kind == pb.ACTION_KIND_RESCUE
    await sight(guest, role=role, **(dict(hurt=False, bleeding=False, stock=1) | outcome))
    activity = await watch
    decision, = records
    assert decision.choice == "recover" and decision.result.status == "cancelled"
    assert activity.operations == 1 and activity.confirmed == 0
    assert decision.observed_transition is expected
    assert activity.observed_transitions["recover"] == int(expected)
    action = dict(goal="recover", generation=decision.before.generation, ok=False, reason=decision.result.reason,
                  self_care=recovery.receipt(decision),
                  **{k: decision.before.facts[k] for k in ("day", "phase", "revision")})
    result = recovery.reconcile([dict(summary=dict(role=role), actions=[action], self_transitions=int(expected))])
    assert result["self_observed"] == result["self_" + role] == int(expected)
    assert result["self_stopped"] == result["self_attempts"] == result["self_games"] == 1
    if expected:
        goal, = duties.Duties()(decision.before).goals
        for result in (replace(decision.result, calls=0), replace(decision.result, calls=2),
                       replace(decision.result, confirmed=1), replace(decision.result, status="succeeded")):
            assert not goal.observed_transition(decision.before, result, decision.after)


def row():
    start = dict(day=1, phase="night", out=False, bleeding=True, wounded=True,
                 revision=11, sequence=10, bandages=3, status="playing")
    end = dict(start, revision=12, sequence=12, bandages=2, wounded=False, bleeding=False)
    receipt = dict(before=start, after=end, calls=1, confirmed=0, seen=True, result="cancelled")
    action = dict(day=1, phase="night", revision=11, generation="1:night:0:1", goal="recover",
                  reason="cancelled", ok=False, self_care=receipt)
    return dict(actions=[action], self_transitions=1, summary=dict(role="vampire"))


@pytest.mark.parametrize("where,override", [
    ("person", dict(self_transitions=True)), ("person", dict(self_transitions=0)),
    ("action", dict(goal="rescue")), ("action", dict(revision=0)), ("action", dict(self_care=None)),
    ("action", dict(ok=True)), ("action", dict(reason="completed")), ("action", dict(day=True)),
    ("self_care", dict(seen=False)), ("self_care", dict(seen=1)), ("self_care", dict(calls=2)),
    ("self_care", dict(calls=0)), ("self_care", dict(confirmed=1)), ("self_care", dict(result="expired")),
    ("before", dict(bleeding=False)), ("before", dict(out=True)), ("before", dict(phase="voting")),
    ("before", dict(bandages=2)), ("after", dict(bandages=True)), ("after", dict(status="truncated")),
    ("after", dict(status="terminated")), ("after", dict(phase="day")), ("after", dict(bleeding=True)),
    ("after", dict(wounded=True)), ("after", dict(bandages=1)), ("after", dict(day=2)),
    ("after", dict(sequence=10)), ("after", dict(revision=11)), ("after", dict(text="test")),
])
def test_reject_forged_observation(where, override):
    person = row()
    action = person["actions"][0]
    doc = action["self_care"]
    dict(person=person, action=action, self_care=doc, **doc)[where].update(override)
    with pytest.raises(ValueError):
        recovery.reconcile([person])


def test_preserve_old_records_without_credit_and_refuse_partial_capture():
    old = dict(actions=[dict(goal="recover", reason="cancelled")])
    assert not recovery.reconcile([old])
    with pytest.raises(ValueError):
        recovery.reconcile([row(), old])
    assert recovery.reconcile([row(), row()])["self_vampire"] == 2


def test_each_new_self_treatment_requires_another_wounded_observation():
    speaker = row()
    other, = row()["actions"]
    speaker["actions"].append(other)
    speaker["self_transitions"] = 2
    with pytest.raises(ValueError):
        recovery.reconcile([speaker])
    other.update(revision=14)
    other["self_care"]["before"].update(revision=14, sequence=16)
    other["self_care"]["after"].update(revision=16, sequence=17)
    assert recovery.reconcile([speaker])["self_observed"] == 2
