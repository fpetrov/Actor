import asyncio

import pytest

from actor_vigil import duties, pb
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        yield session
    finally:
        session.close()


def tasks(guest, convene=False):
    env = duties.controller_port(guest)
    frame = env.read()
    agenda = duties.Duties(convene=convene)(frame)
    goals = {}
    for goal in agenda.goals:
        goal.recipe.checked(env)
        if goal.feasible(frame):
            goals[goal.name] = goal
    return frame, goals


async def test_goals_respect_current_work_and_daylight(guest):
    work = {"order": {"destination": {"x": 350, "y": 12}}, "workshop": {"x": 1, "y": 2},
            "shop": {"x": 51, "y": 52}, "belfry": {"x": 8, "y": 4}}
    await observe(guest, work=work, clock=.31, notice="private")
    frame, goals = tasks(guest)
    assert {"craft", "order", "provision"} <= goals.keys()
    assert "private" not in str(frame.facts)
    await observe(guest, work=work, field_order_required=True)
    assert "craft" not in tasks(guest)[1]
    await observe(guest, work=work, works=2)
    assert "order" in tasks(guest)[1]
    await observe(guest, work=work, works=3)
    assert tasks(guest)[1].keys() == {"provision"}
    await observe(guest, work=work, clock=.67, available=[pb.ACTION_KIND_RING])
    assert tasks(guest, True)[1]["convene"].priority == 60
    assert "convene" not in tasks(guest)[1]


async def test_hunt_keeps_reward_orders_and_uses_crafted_seal(guest):
    work = {"order": {"destination": {"x": 350, "y": 12}}, "engineer": {"x": 100, "y": 110}}
    materials = [{"slot": 1, "item": "SilverDust", "count": 2},
                 {"slot": 2, "item": "Resin", "count": 1},
                 {"slot": 3, "item": "Cloth", "count": 1}]
    await observe(guest, work=work, monster_removal_required=True, works=8,
                  inventory=materials, coins=3)
    _, goals = tasks(guest)
    assert "order" in goals
    craft = goals["craft_equipment"].recipe.steps[0].action.arguments
    assert craft == {"item": "AshSeal", "operation": "make", "max_spend": 3}

    shop = {**work, "shop": {"x": 120, "y": 110}}
    await observe(guest, work=shop, monster_removal_required=True, trade=5, coins=12)
    first_material = tasks(guest)[1]["buy_equipment"].recipe.steps[0].action.arguments
    assert first_material == {"item": "Copper", "operation": "buy", "max_spend": 3}

    beast = {"ref": duties.BEAST, "at": {"x": 115, "y": 100}, "targetable": True, "restrained": True}
    seal = [{"slot": 1, "item": "AshSeal", "count": 1}]
    await observe(guest, "night", monster_removal_required=True, can_move=True, inventory=seal, selected=1,
                  nearby={"people": [beast]}, available=[pb.ACTION_KIND_USE])
    frame, goals = tasks(guest)
    assert duties.urgency(frame) == 96
    assert goals["seal_monster"].recipe.steps[0].action.arguments["target"] == duties.BEAST


async def test_rescue_interrupt_only_with_means_and_current_target(guest):
    people = {"people": [{"ref": 12, "wounded": True, "at": {"x": 30, "y": 50}}]}
    await observe(guest, nearby=people)
    frame, jobs = tasks(guest)
    assert "rescue" not in jobs and duties.urgency(frame) == 0
    stock = [{"slot": 3, "item": "Bandage", "count": 1}]
    await observe(guest, nearby=people, inventory=stock)
    frame, jobs = tasks(guest)
    assert jobs["rescue"].recipe.steps[0].action.arguments["target"] == 12 and duties.urgency(frame) == 90
    await observe(guest, nearby=people, inventory=stock, bleeding=True, available=[pb.ACTION_KIND_RESCUE])
    frame, jobs = tasks(guest)
    assert duties.urgency(frame) == 100 and jobs.keys() == {"recover"}


async def test_night_and_anonymous_transform(guest):
    await observe(guest, role="vampire", work={"workshop": {"x": 10, "y": 20}},
                  nearby={"sites": [{"kind": "rune", "at": {"x": 10, "y": 9}}]})
    assert tasks(guest)[1]["attune"].priority > tasks(guest)[1]["cover"].priority
    await observe(guest, "night", role="vampire", can_move=True, runes=3, available=[pb.ACTION_KIND_TRANSFORM])
    assert tasks(guest)[1].keys() == {"change"}
    await observe(guest, "night", role="werewolf", transformed=True, can_move=True,
                  available=[pb.ACTION_KIND_INTERACT])
    assert tasks(guest)[1].keys() == {"lunge"}
    await observe(guest, "night", role="werewolf", transformed=True, can_move=True,
                  nearby={"people": [{"ref": 5, "at": {"x": 180, "y": 1}}]})
    assert tasks(guest)[1]["pursue"].recipe.steps[0].action.arguments["target"] == 5
    await observe(guest, "night", can_move=True, inventory=[{"slot": 2, "item": "SunPowder", "count": 1}],
                  selected=2, available=[pb.ACTION_KIND_USE],
                  nearby={"people": [{"ref": 10000, "targetable": True, "at": {"x": 120, "y": 100}}]})
    frame, tasks_now = tasks(guest)
    assert duties.urgency(frame) == 75
    assert tasks_now["defend"].recipe.steps[0].action.arguments["target"] == duties.BEAST


async def test_controller_uses_real_mask_scheduler_and_private_result(guest):
    await observe(guest, works=2, work={"shop": {"x": 100, "y": 105}}, available=[pb.ACTION_KIND_BUY])
    records = []
    driver = duties.director(guest, record=records.append)
    run = asyncio.create_task(driver.run(seconds=2))
    command = await asyncio.wait_for(acknowledge(guest), 1.)
    assert command.kind == pb.ACTION_KIND_BUY
    await observe(guest, works=2, coins=0, inventory=[{"slot": 1, "item": "Bandage", "count": 1}])
    async with asyncio.timeout(1):
        while not records:
            await asyncio.sleep(.003)
    await observe(guest, "ended", result="village")
    report = await run
    assert report.outcome == "village" and report.operations == 1 and report.confirmed == 1
    assert records[0].choice == "provision" and records[0].after.facts["item.bandage"] == 1


async def test_council_owner_mask_and_accounted_silence(guest):
    me = {"self": 2, "seats": [{"number": 2}, {"number": 3}]}
    await observe(guest, "voting", council=me, available=[pb.ACTION_KIND_VOTE])
    assert tasks(guest)[1]["vote"].recipe.steps[0].action.arguments == {"operation": "vote", "index": 0}
    await observe(guest, "voting", council={**me, "voted": True})
    assert not tasks(guest)[1]
    await observe(guest, "discussion", council=me, available=[pb.ACTION_KIND_SPEAK])
    assert not tasks(guest)[1]
    await observe(guest, "discussion", council=me, available=[pb.ACTION_KIND_SPEAK],
                  inventory=[{"slot": 4, "item": "Bandage", "count": 1}])
    assert tasks(guest)[1].keys() == {"pledge"}
