import asyncio
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from actor.core.v1 import actor_pb2 as core
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import CHANGE, COUNCIL, NEARBY, WATCH, WORK, pb
from actor_vigil.actions import Action
from actor_vigil.craft import key_for
from actor_vigil.events import event_rules
from actor_vigil.play import Destination
from actor_vigil.skills import Market
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        async with asyncio.timeout(5):
            yield session
    finally:
        session.close()


def controller(session):
    return SkillScheduler(session, SkillRegistry.discover())


async def test_watch_privacy_and_scope(guest):
    await observe(guest, role="vampire", notice="private speech", available=[pb.ACTION_KIND_TRADE])
    assert guest.privacy.private_activity
    assert guest.privacy.has_private_data
    assert {p.data_policy for p in guest.world.observations.values()} == {"session_only"}
    assert guest.world.latest(pb.WatchObservation, capability_id=WATCH).role == "vampire"
    await observe(guest, owner="other")
    assert guest.world.latest(pb.WatchObservation, entity_id="other", capability_id=WATCH) is None
    for fields in ({"role": "rogue"}, {"revision": 2}, {"result": "village"},
                   {"coins": 2, "position": pb.Point(x=float("nan"))}):
        await observe(guest, **fields)
        assert guest.world.latest(pb.WatchObservation, capability_id=WATCH).role == "vampire"
    assert "private speech" not in str(guest.summary())


@pytest.mark.parametrize("reason,urgent", [
    ("phase", True), ("ended", True), ("wounded", True), ("order", False), ("recovered", False),
])
async def test_private_transitions_have_different_urgency(guest, reason, urgent):
    rules = {rule.capability_id: rule for rule in event_rules()}
    assert rules.keys() == {WATCH, WORK, NEARBY, COUNCIL, CHANGE}
    rule = rules[CHANGE]
    stamp = await observe(guest)
    entry = SimpleNamespace(entity_id="actor-1", capability_id=CHANGE,
                            payload=pb.ChangeEvent(stamp=stamp, reason=reason))
    assert rule.accept(guest, entry)
    event = SimpleNamespace(entry=entry)
    assert rule.hints(event).potentially_critical is urgent
    assert rule.assess(None, event).should_interrupt_skill is urgent
    assert rule.data_policy == "session_only"


async def test_reject_partial_view_and_closed_ballot_leaks(guest):
    await observe(guest, "voting", council={"self": 1, "seats": [{"number": 1, "votes": 2}]})
    assert guest.world.latest(pb.CouncilObservation, capability_id=COUNCIL) is None
    await observe(guest, "day", role="vampire", nearby={"people": [{"ref": 0}]})
    assert not any(s["id"].startswith("vigil.") for s in controller(guest).registry.catalog(guest))


@pytest.mark.parametrize("model,fields", [
    (Action, {"operation": "start"}), (Action, {"operation": "drop", "slot": 1}),
    (Action, {"operation": "swap", "slot": 1, "item": "Bread", "other_slot": 1}),
    (Action, {"operation": "speak", "text": "bad\nwords"}), (Action, {"operation": "speak", "text": "<b>"}),
    (Action, {"operation": "vote", "index": True}), (Action, {"operation": "vote"}),
    (Action, {"operation": "buy", "index": 15}), (Action, {"operation": "fly", "index": 5}),
    (Action, {"operation": "torch", "whole_stack": True}), (Action, {"operation": "job", "target": 3}),
    (Action, {"operation": "tool", "tool": "unknown"}), (Action, {"operation": "use", "slot": 1, "item": "Cod"}),
    (Market, {"item": "Flour", "max_spend": 3}),
    (Destination, {"place": "point", "x": 2.0}), (Destination, {"place": "person"}),
    (Destination, {"place": "order", "x": 1}), (Destination, {"place": "rune", "within": 1}),
    (Destination, {"place": "roost", "roost": 6}), (Destination, {"place": "shop", "target": 1}),
])
def test_reject_invalid_action_or_destination_before_dispatch(model, fields):
    with pytest.raises(ValidationError):
        model.model_validate(fields)


def test_puzzle_policy_only_uses_the_current_display_or_heard_notes():
    notes = {}
    assert key_for(1, pb.Puzzle(shown=[0, 1, 4], placed=[0, 1]), notes, "either") == "down"
    assert key_for(2, pb.Puzzle(shown=[1, 2, 3], placed=[2, 0, 0]), notes, "either") == "undo"
    assert key_for(4, pb.Puzzle(listening=True, playing_note=2), notes, "either") is None
    assert key_for(4, pb.Puzzle(), notes, "either") == "down"
    assert key_for(4, pb.Puzzle(stage=1), notes, "either") == "press"
    assert not notes
    assert key_for(5, pb.Puzzle(shown=[4, 1, 2, 3], placed=[1, 2, 3, 4]), notes, "standard") == "left"


async def test_cancellation_stops_a_renewable_intent(guest):
    await observe(guest)
    scheduler = controller(guest)
    async with asyncio.timeout(2):
        task = asyncio.create_task(scheduler.run("vigil.navigate", {"place": "point", "x": 200, "y": 140}))
        nav = await acknowledge(guest)
        assert nav.destination.x == 200 and not nav.stop
        await scheduler.cancel()
        result = await task
        assert result.status == "cancelled" and result.commands_sent == 2
        assert (await acknowledge(guest)).stop
        assert scheduler.report()["skills"][-1]["skill_id"] == "[private_activity]"


async def test_incorrect_item_arguments_never_reach_bridge(guest):
    await observe(guest, inventory=[{"slot": 1, "item": "Bread", "count": 1}],
                  available=[pb.ACTION_KIND_DROP])
    result = await controller(guest).run("vigil.interact", {"operation": "drop", "slot": 1, "item": "Oil"})
    assert result.reason == "pocket_changed" and guest.next_command_id == 0


async def test_market_waits_for_inventory_and_coin_readback(guest):
    view = {"work": {"shop": {"x": 100, "y": 100}}, "available": [pb.ACTION_KIND_BUY]}
    await observe(guest, **view)
    scheduler = controller(guest)
    async with asyncio.timeout(2):
        task = asyncio.create_task(scheduler.run("vigil.market", {"item": "Bandage", "max_spend": 3}))
        action = await acknowledge(guest)
        assert action.kind == pb.ACTION_KIND_BUY
        await observe(guest, coins=0, **view)
        await asyncio.sleep(.01)
        assert not task.done()
        await observe(guest, coins=0, inventory=[{"slot": 1, "item": "Bandage", "count": 1}], **view)
        result = await task
        assert result.status == "succeeded" and result.output["coins_delta"] == -3
        assert scheduler.report()["skills"][0]["output"] == {"redacted": True}


@pytest.mark.parametrize("limit,reason", [(2, "missing_material"), (3, "dispatch_rejected")])
async def test_market_budget_and_command_rejection(guest, limit, reason):
    await observe(guest, work={"shop": {"x": 99, "y": 99}}, available=[pb.ACTION_KIND_BUY])
    async with asyncio.timeout(2):
        task = asyncio.create_task(controller(guest).run("vigil.market", {"item": "Bandage", "max_spend": limit}))
        if limit == 3:
            await acknowledge(guest, core.COMMAND_STATUS_REJECTED)
        assert (await task).reason == reason


async def test_vote_is_confirmed_even_when_last_ballot_ends_the_phase(guest):
    seats = [{"number": 1}, {"number": 2}]
    await observe(guest, "voting", council={"self": 1, "seats": seats}, available=[pb.ACTION_KIND_VOTE])
    async with asyncio.timeout(2):
        task = asyncio.create_task(controller(guest).run("vigil.interact", {"operation": "vote", "index": 2}))
        assert (await acknowledge(guest)).index == 2
        await observe(guest, "verdict", council={"self": 1, "seats": seats, "voted": True, "own_choice": 2})
        assert (await task).status == "succeeded"


async def test_a_new_round_cannot_complete_a_previous_order(guest):
    card = {"offer": 0, "stage": 0, "destination": {"x": 100, "y": 100}, "coins": 5}
    await observe(guest, work={"order": card}, available=[pb.ACTION_KIND_JOB])
    async with asyncio.timeout(2):
        task = asyncio.create_task(controller(guest).run("vigil.field_order", {}))
        assert (await acknowledge(guest)).kind == pb.ACTION_KIND_JOB
        await observe(guest, round=2, coins=8, work={"order": {**card, "completed_today": 1}})
        assert (await task).reason == "watch_changed"


async def test_rescue_requires_bandage_without_explicit_purchase(guest):
    await observe(guest, nearby={"people": [{"ref": 2, "at": {"x": 110, "y": 101}, "wounded": True}]})
    result = await controller(guest).run("vigil.rescue", {"target": 2})
    assert result.reason == "supply_needed" and not result.commands_sent


async def test_rescue_requires_the_same_patient_to_recover(guest):
    async def patient(*, held, wounded, target=2):
        await observe(guest, inventory=[{"slot": 1, "item": "Bandage", "count": 1}] if held else [],
            selected=1 if held else 0, available=[pb.ACTION_KIND_USE] if held else [],
            nearby={"people": [{"ref": target, "at": {"x": 110, "y": 101}, "wounded": wounded, "targetable": held}]})

    await patient(held=True, wounded=True)
    async with asyncio.timeout(2):
        task = asyncio.create_task(controller(guest).run("vigil.rescue", {"target": 2}))
        assert (await acknowledge(guest)).target == 2
        await patient(held=False, wounded=False, target=3)
        assert (await task).reason == "healing_unconfirmed"


@pytest.mark.parametrize("code,coins,closed,reason", [
    ("Unavailable", 5, True, ""), ("Unavailable", 3, True, "craft_unconfirmed"),
    ("Unavailable", 5, False, "dispatch_rejected"), ("WatchChanged", 5, True, "dispatch_rejected"),
])
async def test_mill_finishes_during_last_key_change(guest, code, coins, closed, reason):
    bench = {"puzzle": {"gauge": .2, "target": .46, "progress": .96}}
    await observe(guest, trade=3, work=bench, available=[pb.ACTION_KIND_TOOL])
    async with asyncio.timeout(2):
        task = asyncio.create_task(controller(guest).run("vigil.craft", {}))
        cmd = await acknowledge(guest, core.COMMAND_STATUS_REJECTED, code=code)
        assert cmd.hold == "right"
        await observe(guest, trade=3, coins=coins, work={} if closed else bench)
        result = await task
        assert result.reason == reason
        if not reason:
            assert result.status == "succeeded" and result.output["coins_delta"] == 2
            assert result.commands_sent == 1


async def test_rune_interaction_waits_for_stable_arrival_and_server_increment(guest):
    async def altar(distance, collected=0):
        await observe(guest, role="werewolf", runes=collected, available=[pb.ACTION_KIND_INTERACT],
                      nearby={"sites": [{"kind": "rune", "at": {"x": 100 + distance, "y": 100}}]})

    await altar(29)
    async with asyncio.timeout(2):
        task = asyncio.create_task(controller(guest).run("vigil.runes", {"count": 1}))
        assert (await acknowledge(guest)).within == 21
        await altar(20)
        assert (await acknowledge(guest)).stop
        await altar(28)
        await asyncio.sleep(.01)
        assert guest.next_command_id == 2
        await altar(21)
        assert (await acknowledge(guest)).kind == pb.ACTION_KIND_INTERACT
        await altar(21)
        await asyncio.sleep(.01)
        assert not task.done()
        await altar(300, 1)
        result = await task
        assert result.status == "succeeded" and result.commands_sent == 3


async def test_full_bag_rejects_buy_before_movement_and_making_can_free_the_last_pocket(guest):
    inventory = [{"slot": k, "item": name, "count": 1}
                 for k, name in enumerate(("Oil", "Cloth", "Glass", "Copper", "SilverDust"), 1)]
    point = {"x": 100, "y": 100}
    view = dict(work={"shop": point, "engineer": point}, available=[pb.ACTION_KIND_MAKE, pb.ACTION_KIND_BUY])
    await observe(guest, **view, inventory=inventory)
    actions = controller(guest)
    failed = await actions.run("vigil.market", {"item": "Bread", "max_spend": 2})
    assert failed.reason == "missing_material" and guest.next_command_id == 0
    async with asyncio.timeout(2):
        task = asyncio.create_task(actions.run("vigil.market", {
            "item": "MirrorCharm", "operation": "make", "max_spend": 3}))
        action = await acknowledge(guest)
        assert action.kind == pb.ACTION_KIND_MAKE and action.index == 6
        await observe(guest, coins=0, **view, inventory=inventory[:2] + [
            {"slot": 3, "item": "MirrorCharm", "count": 1}])
        assert (await task).status == "succeeded"


@pytest.mark.parametrize("change", [{"revision": 13}, {"phase": "ringing", "revision": 12},
                                     {"round": 2, "revision": 1}])
async def test_rejected_steering_stops_once_before_waiting_for_a_new_stamp(guest, change):
    old = dict(revision=12, work={"shop": {"x": 400, "y": 100}})
    await observe(guest, **old)
    async with asyncio.timeout(.75):
        task = asyncio.create_task(controller(guest).run("vigil.navigate", {"place": "shop"}))
        move = await acknowledge(guest, core.COMMAND_STATUS_REJECTED, code="WatchChanged")
        assert move.expected.revision == 12 and (await acknowledge(guest)).stop
        await observe(guest, **old)
        assert not (await asyncio.wait((task,), timeout=.03))[0]
        await observe(guest, **change)
        result = await task
        assert result.reason == "dispatch_rejected" and result.commands_sent == 2
        assert result.details["code"] == "WatchChanged"


@pytest.mark.parametrize("end", ["cancel", "close", "timeout"])
async def test_rejection_wait_is_bounded_and_keeps_lease_revocable(guest, end):
    await observe(guest, "discussion", council={"self": 1}, available=[pb.ACTION_KIND_SPEAK])
    scheduler = controller(guest)
    async with asyncio.timeout(1.65 if end == "timeout" else .75):
        task = asyncio.create_task(scheduler.run("vigil.say", {"voice": "council", "text": "Проверим?"}))
        await acknowledge(guest, core.COMMAND_STATUS_REJECTED, code="WatchChanged")
        assert not (await asyncio.wait((task,), timeout=.03))[0]
        if end == "cancel":
            await scheduler.cancel()
        if end == "close":
            guest.close()
        result = await task
        assert result.commands_sent == 1
        assert result.reason == {"cancel": "cancelled", "close": "session_disconnected",
                                 "timeout": "dispatch_rejected"}[end]


@pytest.mark.parametrize("code", ["Unavailable", "InvalidAction", "WatchChanged"])
async def test_unrelated_rejection_or_already_cached_new_stamp_returns_immediately(guest, code):
    await observe(guest, revision=10, available=[pb.ACTION_KIND_RING])
    async with asyncio.timeout(.75):
        task = asyncio.create_task(controller(guest).run("vigil.interact", {"operation": "ring"}))
        action = await acknowledge(guest, core.COMMAND_STATUS_REJECTED, code=code)
        assert action.expected.revision == 10
        if code == "WatchChanged":
            await observe(guest, revision=11)
        result = await task
        assert result.commands_sent == 1 and result.reason == "dispatch_rejected"
        assert result.details["code"] == code


async def test_rejected_bench_hold_releases_without_a_new_snapshot(guest):
    await observe(guest, trade=3, work={"puzzle": {"gauge": .2, "target": .46, "progress": .96}},
                  available=[pb.ACTION_KIND_TOOL, pb.ACTION_KIND_CLOSE])
    async with asyncio.timeout(.75):
        task = asyncio.create_task(controller(guest).run("vigil.craft", {}))
        cmd = await acknowledge(guest, core.COMMAND_STATUS_REJECTED, code="WatchChanged")
        assert cmd.hold == "right"
        assert (await acknowledge(guest)).kind == pb.ACTION_KIND_CLOSE
        result = await task
        assert result.commands_sent == 2 and result.reason == "dispatch_rejected"


async def test_director_reconsiders_a_vote_without_issuing_another_stale_route(registry):
    from vigil_refresh import watch

    extra, _, _ = await watch(registry, 80)
    assert extra == 0
