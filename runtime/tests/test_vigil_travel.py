"""Transfer plans originate from private owner snapshots and require real arrival."""
import asyncio

import pytest

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import duties, jobs, pb, travel
from actor_vigil.actions import Action, changed
from actor_vigil.play import View
from vigil_cases import acknowledge, connection, observe


def point(x):
    return dict(x=x, y=100)


def sites():
    return [dict(kind="roost", at=point(x), index=i) for i, x in ((0, 100), (3, 1100), (4, 600))]


def flags(x=100, *, active=True, pads=None, target=None, **custom):
    state = dict(role="vampire", can_move=True, transformed=True, clock=.83,
                 position=point(x), available=[pb.ACTION_KIND_FLY] if active else [])
    state.update(custom)
    return dict(nearby=dict(sites=sites() if pads is None else pads,
                            people=[] if target is None else [dict(ref=2, at=point(target))]),
                work=dict(belfry=point(1100)), **state)


def scene(x=100, *, phase="night", seq=1, **custom):
    raw = flags(x, **custom)
    stamp = pb.Stamp(revision=seq, phase=phase, day=1, round=1)
    around = pb.NearbyObservation(stamp=stamp, **raw.pop("nearby"))
    work = pb.WorkObservation(stamp=stamp, **raw.pop("work"))
    return View(seq, pb.WatchObservation(stamp=stamp, **raw), work, around, pb.CouncilObservation(stamp=stamp))


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        yield session
    finally:
        session.close()


def run(guest, skill="travel", **args):
    return asyncio.create_task(SkillScheduler(guest, SkillRegistry.discover()).run("vigil." + skill, args))


@pytest.mark.parametrize("custom", [dict(role="villager"), dict(role="werewolf"), dict(transformed=False),
                                    dict(phase="day"), dict(can_move=False), dict(out=True),
                                    dict(flight_remaining=.1), dict(wounded=True), dict(changing=True),
                                    dict(flight_cooldown=-.8), dict(restrained=1.)])
def test_travel_availability_is_owner_and_form_specific(custom):
    view = scene(**custom)
    assert "vigil.travel" not in jobs.from_view(view, "owner", "watch").legal
    assert travel.plan(view, travel.Travel(place="point", x=1000, y=100)) is None


def test_duty_uses_transfer_without_revealing_locations_or_overriding_an_interaction():
    def job(view):
        frame = duties.enrich(jobs.from_view(view, "owner", "watch"), view)
        return duties.Duties()(frame).goals[0].recipe.steps[0].action

    assert job(scene()).name == "vigil.travel"
    assert job(scene(role="werewolf")).name == "vigil.navigate"
    assert job(scene(flight_cooldown=41., active=False)).name == "vigil.navigate"
    assert job(scene(x=950, active=False)).name == "vigil.navigate"
    assert job(scene(target=560)).arguments == {"place": "person", "within": 10., "target": 2}
    assert job(scene(available=[pb.ACTION_KIND_INTERACT])).name == "vigil.interact"
    assert travel.pads(scene(role="villager")) == {}


def test_flight_uses_only_observed_distinct_pads_and_respects_the_remaining_night():
    end = travel.Travel(place="belfry")
    choice = travel.plan(scene(), end)
    assert (choice.entry, choice.exit) == (0, 3)
    assert travel.plan(scene(clock=.245), end) is None
    assert travel.plan(scene(x=1000), end) is None
    assert travel.plan(scene(flight_cooldown=39., active=False), end) is None
    assert travel.plan(scene(pads=sites()[:1]), end) is None
    far = scene(x=300, flight_cooldown=1., active=False)
    assert travel.plan(far, end) is not None and travel.plan(far, end, boarding=True) is None
    with pytest.raises(travel.SkillError, match="distinct"):
        travel.plan(scene(pads=sites()*2), end)


@pytest.mark.parametrize("custom", [dict(x=100), dict(x=1100, flight_remaining=1.2), dict(x=600)])
def test_departure_only_and_wrong_exit_do_not_prove_arrival(custom):
    intent = Action(operation="fly", index=3)
    assert not changed(intent, scene(), scene(seq=2, flight_cooldown=41., **custom))
    assert changed(intent, scene(), scene(x=1100, seq=2, flight_cooldown=40.))


@pytest.mark.parametrize("index", [0, 2])
async def test_current_or_unlisted_destination_cannot_dispatch(guest, index):
    await observe(guest, "night", **flags())
    result = await run(guest, "interact", operation="fly", index=index)
    assert result.reason == "flight_unavailable" and not result.commands_sent


async def test_no_flight_after_target_disappears_during_approach(guest):
    async with asyncio.timeout(3):
        await observe(guest, "night", **flags(190, active=False, target=600))
        task = run(guest, place="person", target=2)
        step = await acknowledge(guest)
        assert step.destination.x == 100
        await observe(guest, "night", **flags(105))
        assert (await acknowledge(guest)).stop
        result = await task
        assert result.reason == "destination_changed" and result.commands_sent == 2


async def test_stop_then_approach_closer_only_when_launch_not_yet_offered(guest):
    async with asyncio.timeout(3):
        await observe(guest, "night", **flags(210, active=False))
        task = run(guest, place="belfry")
        initial = await acknowledge(guest)
        assert initial.destination.x == 100 and initial.within == 14
        await observe(guest, "night", **flags(112, active=False))
        assert (await acknowledge(guest)).stop
        await asyncio.sleep(.01)  # Next server tick after the stop receipt.
        await observe(guest, "night", **flags(112, active=False))
        again = await acknowledge(guest)
        assert again.destination.x == 100 and again.within == 4
        await observe(guest, "night", **flags(107))
        assert (await acknowledge(guest)).stop
        await asyncio.sleep(.01)
        await observe(guest, "night", **flags(107))
        jump = await acknowledge(guest)
        assert jump.kind == pb.ACTION_KIND_FLY and jump.index == 3
        await observe(guest, "night", **flags(107, active=False, flight_cooldown=42., flight_remaining=1.8))
        await asyncio.sleep(.01)
        assert not task.done()
        await observe(guest, "night", **flags(1100, active=False, flight_cooldown=41., flight_remaining=.8))
        await asyncio.sleep(.01)
        assert not task.done()
        await observe(guest, "night", **flags(1100, active=False, flight_cooldown=40.))
        result = await task
        assert result.status == "succeeded" and result.output["effect"] == "flight_arrived"
        assert result.commands_sent == 5


async def test_finish_on_foot_after_arriving_at_the_exit(guest):
    async with asyncio.timeout(3):
        await observe(guest, "night", **flags(1100))
        task = run(guest, place="point", x=140., y=100.)
        jump = await acknowledge(guest)
        assert jump.kind == pb.ACTION_KIND_FLY and jump.index == 0
        await observe(guest, "night", **flags(100, active=False, flight_cooldown=40.))
        approach = await acknowledge(guest)
        assert approach.destination.x == 140
        await observe(guest, "night", **flags(135, active=False, flight_cooldown=39.))
        assert (await acknowledge(guest)).stop
        assert (await task).output["effect"] == "flight_arrived"


async def test_recheck_before_launch_if_the_target_moves_into_walking_range(guest):
    async with asyncio.timeout(3):
        await observe(guest, "night", **flags(180, active=False, target=600))
        task = run(guest, place="person", target=2)
        assert (await acknowledge(guest)).destination.x == 100
        await observe(guest, "night", **flags(109, target=600))
        assert (await acknowledge(guest)).stop
        await asyncio.sleep(.01)
        await observe(guest, "night", **flags(109, target=185))
        assert (await acknowledge(guest)).destination.x == 185
        await observe(guest, "night", **flags(178, active=False, target=185))
        assert (await acknowledge(guest)).stop
        assert (await task).output["effect"] == "arrived"


async def test_flight_cannot_continue_into_a_different_phase(guest):
    async with asyncio.timeout(3):
        await observe(guest, "night", **flags())
        task = run(guest, place="belfry")
        assert (await acknowledge(guest)).index == 3
        await observe(guest, "day", **flags(1100, active=False, transformed=False,
                                             flight_cooldown=40., clock=.26))
        result = await task
        assert result.reason == "watch_changed" and result.commands_sent == 1


async def test_eligibility_lost_at_launch_keeps_walking_without_an_extra_wait(guest):
    async with asyncio.timeout(3):
        await observe(guest, "night", **flags(190, active=False))
        task = run(guest, place="belfry")
        assert (await acknowledge(guest)).destination.x == 100
        await observe(guest, "night", **flags(112))
        assert (await acknowledge(guest)).stop
        await asyncio.sleep(.01)
        await observe(guest, "night", **flags(110, active=False, flight_cooldown=42.))
        assert (await acknowledge(guest)).destination.x == 1100
        await observe(guest, "night", **flags(1099, active=False, flight_cooldown=30.))
        assert (await acknowledge(guest)).stop
        assert (await task).output["effect"] == "arrived"


def test_night_card_uses_only_the_owners_open_indices():
    from actor_vigil.guidance import Question, rule_card
    query = Question(topic="night")
    assert rule_card(query, scene(role="werewolf"))["openRoosts"] == []
    card = rule_card(query, scene(pads=sites()[:2]))
    assert card["openRoosts"] == [0, 3]
    assert card["roostReach"] == 33. and card["changedSpeed"] == 94.


@pytest.mark.parametrize("v,choices", [
    (scene(), (3, 4)), (scene(600), (0, 3)), (scene(active=False), ()), (scene(200), ()),
    (scene(role="villager"), ()), (scene(flight_cooldown=1), ()), (scene(wounded=True), ()),
    (scene(phase="day"), ()), (scene(clock=.4), ()),
])
def test_indexed_flight_mask_excludes_current_roost_and_private_or_inactive_choices(v, choices):
    from actor_vigil.actions import indexed_choices
    from actor_vigil.guidance import Question, rule_card

    assert indexed_choices(v)["fly"] == choices
    assert rule_card(Question(topic="options"), v)["fly"] == list(choices)
    for index in choices:
        assert Action(operation="fly", index=index).fields(v) == {"index": index}
