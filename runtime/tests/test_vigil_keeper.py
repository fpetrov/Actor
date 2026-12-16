import asyncio

import pytest

from actor_vigil import duties, keeper, pb
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        yield session
    finally:
        session.close()


KIT = [{"slot": 1, "item": "Bandage", "count": 1}]
POSTS = {"shop": {"x": 600, "y": 100}, "engineer": {"x": 20, "y": 720},
         "workshop": {"x": 100, "y": 90}, "belfry": {"x": 180, "y": 120}}


async def setup(guest, *, phase="night", **kwargs):
    await observe(guest, phase, **{"work": POSTS, "can_move": True, "inventory": KIT, "works": 3, **kwargs})


def inspect(outlook, guest):
    env = duties.controller_port(guest, outlook)
    f = env.read()
    goals = keeper.Keeper()(f).goals
    for g in goals:
        g.recipe.checked(env)
    return f, {g.name: g for g in goals if g.feasible(f)}


async def test_unseen_patient_is_not_recovered_and_new_incidents_are_distinct(guest):
    outlook = keeper.Outlook()
    p = {"ref": 3, "at": {"x": 170, "y": 140}, "wounded": True}
    async def sight(*people):
        await setup(guest, nearby={"people": people})
        return inspect(outlook, guest)

    f, goals = await sight(p)
    assert goals["approach"].incident == f.facts["wound"] == "patient.3.1"
    assert keeper.urgency(f) == 88
    await sight()
    await sight(p)
    assert outlook.wounds[3] == 1 and not outlook.profile["recoveries_seen"]
    await sight({**p, "wounded": False})
    assert outlook.profile["recoveries_seen"] == 1
    f, _ = await sight(p)
    assert f.facts["wound"] == "patient.3.2"
    await setup(guest, round=2)
    with pytest.raises(ValueError):
        outlook(guest)


async def test_aid_at_fire_interrupts_travel_without_repeating_it(guest):
    async def patient(x, wound=True, held=True):
        await setup(guest, inventory=KIT if held else [],
                    available=[pb.ACTION_KIND_RESCUE] if x < 126 and wound else [],
                    nearby={"people": [{"ref": 3, "at": {"x": x, "y": 100}, "wounded": wound}]})
    await patient(350)
    records = []
    driver, outlook = keeper.controller(guest, record=records.append)
    async with asyncio.timeout(3):
        run = asyncio.create_task(driver.run(seconds=2.5, limit=2))
        assert (await acknowledge(guest)).within == 18
        await patient(120)
        cmd = await acknowledge(guest)
        if isinstance(cmd, pb.NavigateCommand):
            assert cmd.stop
            cmd = await acknowledge(guest)
        assert cmd.kind == pb.ACTION_KIND_RESCUE
        await patient(120, False, False)
        result = await run
    assert [r.choice for r in records] == ["approach", "rescue"]
    assert records[-1].result.confirmed == 1 and result.preemptions == 1
    assert outlook.profile["recoveries_seen"] == 1


async def test_several_patients_or_partial_view_require_explicit_target(guest):
    for multiple in (True, False):
        p = {"ref": 4, "at": {"x": 110, "y": 108}, "wounded": True}
        await setup(guest, available=[pb.ACTION_KIND_RESCUE],
                    nearby={"people": [p, {**p, "ref": 5}] if multiple else [p], "partial": not multiple})
        goals = inspect(keeper.Outlook(), guest)[1]
        action = goals["rescue"].recipe.steps[0].action
        assert action.name == "vigil.rescue" and action.arguments == {"target": 4}


async def test_survey_and_shelter_use_observed_movement_destinations(guest):
    outlook = keeper.Outlook()
    await setup(guest)
    f, goals = inspect(outlook, guest)
    assert goals["survey"].incident in {"shop", "engineer"}
    assert f.facts["visit_count"] == 2
    await setup(guest, nearby={"people": [{"ref": duties.BEAST, "at": {"x": 149, "y": 100}}]})
    f, goals = inspect(outlook, guest)
    assert goals["shelter"].incident == "engineer"
    assert "survey" not in goals and keeper.urgency(f) == 93
    await setup(guest, work={})
    assert "survey" not in inspect(outlook, guest)[1]
    await setup(guest, inventory=[])
    assert "survey" not in inspect(outlook, guest)[1]


async def test_purchases_only_when_the_day_task_is_already_met(guest):
    outlook = keeper.Outlook()
    for required in (False, True):
        await setup(guest, phase="day", clock=.51, field_order_required=required)
        goals = inspect(outlook, guest)[1]
        assert ("reserve" in goals) is not required
    await setup(guest, phase="day", clock=.73)
    assert "reserve" not in inspect(outlook, guest)[1]
    await setup(guest, phase="day", role="werewolf")
    assert "reserve" not in inspect(outlook, guest)[1]
