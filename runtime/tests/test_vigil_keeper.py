import asyncio

import pytest

from actor_vigil import duties, hunting, jobs, keeper, pb
from actor_vigil.play import View
from actor_vigil.social_memory import Ledger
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


async def test_armed_villager_closes_with_partner_and_retreats_when_partner_is_lost(guest):
    ears = {"self": 1, "participants": [{"ref": 1, "name": "Лев"}, {"ref": 2, "name": "Рада"}]}
    bow = [{"slot": 1, "item": "Crossbow", "count": 1}, {"slot": 2, "item": "Bolt", "count": 2}]
    beast = {"ref": duties.BEAST, "at": {"x": 220, "y": 100}}
    ally = {"ref": 2, "in_hand": "AshSeal", "at": {"x": 111, "y": 100}}
    choices = keeper.Outlook()

    await setup(guest, inventory=bow, selected=1, earshot=ears, monster_removal_required=True,
                nearby={"people": [ally, beast]}, clock=.85)
    _, goals = inspect(choices, guest)
    route = goals["hunt_close"].recipe.steps[0].action.arguments
    assert route == {"place": "person", "target": duties.BEAST, "within": 64., "hunt_peer": 2}
    assert "evade" not in goals and "shelter" not in goals

    await setup(guest, inventory=bow, selected=1, earshot=ears, monster_removal_required=True,
                nearby={"people": [{**ally, "wounded": True}, beast]}, clock=.85)
    _, goals = inspect(choices, guest)
    assert "hunt_close" not in goals
    assert not hunting.can_close_with_bow(jobs.read_view(guest)[1], 2)
    assert {"shelter", "evade"} & goals.keys()


def test_hunt_partners_require_delivered_offer_and_complementary_reply():
    ears = {"self": 2, "participants": [{"ref": 1, "name": "Лев"}, {"ref": 2, "name": "Рада"}]}
    public = [{"number": 1, "day": 1, "kind": "council", "person": 1,
               "words": hunting.OFFERS["AshSeal"]}]
    council = {"self": 2, "seats": [{"number": 1, "person_ref": 1}, {"number": 2, "person_ref": 2}]}
    bow = [{"slot": 1, "item": "Crossbow", "count": 1}]
    armed = bow + [{"slot": 2, "item": "Bolt", "count": 1}]

    def frame(sequence, inventory):
        stamp = pb.Stamp(round=1, day=1, phase="discussion", revision=sequence)
        watch = pb.WatchObservation(stamp=stamp, role="villager", monster_removal_required=True,
                                    earshot={**ears, "recent": public}, inventory=inventory,
                                    phase_duration_seconds=120, phase_seconds_left=65)
        return View(sequence, watch, pb.WorkObservation(stamp=stamp), pb.NearbyObservation(stamp=stamp),
                    pb.CouncilObservation(stamp=stamp, **council))

    current = frame(1, bow)
    book = Ledger(current.watch, "watch")
    book.observe(current, 21.)
    assert hunting.council_line(current, book, 21.) is None

    current = frame(2, armed)
    book.observe(current, 22.)
    assert hunting.council_line(current, book, 22.) == hunting.acceptance("Лев", "Crossbow")
    assert hunting.agreements(book)[1] == {}

    public.append({"number": 2, "day": 1, "kind": "council", "person": 2,
                   "words": hunting.acceptance("Лев", "Crossbow")})
    book.observe(frame(3, armed), 23.)
    assert hunting.agreements(book)[1] == {1: 2, 2: 1}


async def test_crossbow_hit_interrupts_the_seal_carriers_retreat(guest):
    ears = {"self": 1, "participants": [{"ref": 1, "name": "Марта"}, {"ref": 2, "name": "Лев"}]}
    seal = [{"slot": 1, "item": "AshSeal", "count": 1}]
    beast = {"ref": duties.BEAST, "at": {"x": 179, "y": 100}}
    ally = {"ref": 2, "in_hand": "Crossbow", "at": {"x": 114, "y": 100}}
    outlook = keeper.Outlook()

    async def scene(people):
        await setup(guest, inventory=seal, selected=1, earshot=ears, monster_removal_required=True,
                    nearby={"people": people}, clock=.85)
        return inspect(outlook, guest)

    _, goals = await scene([beast])
    assert {"shelter", "evade"} & goals.keys()
    f, goals = await scene([ally, {**beast, "restrained": True}])
    attack = goals["approach_restrained_monster"]
    assert attack.priority == keeper.urgency(f) == 94
    assert attack.recipe.steps[0].action.arguments["hunt_finish"] is True
    _, goals = await scene([ally, beast])
    assert "approach_restrained_monster" not in goals
