"""Both sides read only one owner's confirmed, recent and directed speech."""
import asyncio

import pytest

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import jobs, pb, sharing
from actor_vigil.dialogue import EXCHANGE, vocabulary
from actor_vigil.guidance import Question, rule_card
from test_vigil_social import KIT, participant, scene, said
from vigil_cases import acknowledge, connection, observe


def item(x=111, name="Bandage", count=1):
    return dict(kind="pickup", at=dict(x=x, y=100), item=name, quantity=count)


def agreed(*, take=False, here=100, mode="aside"):
    ask = said(1, "spare", target=2, mode="whisper", age=1.)
    lay = said(2, "lay", target=1, mode=mode)
    v = scene(ask, lay, me=1 if take else 2, people=[participant(2 if take else 1, here)])
    if take:
        v.nearby.sites.add(**item())
        v.watch.available.append(pb.ACTION_KIND_PICKUP)
    else:
        v.watch.inventory.add(**{**KIT, "count": 2})
        v.watch.available.append(pb.ACTION_KIND_DROP)
    return v


def test_guidance_only_suggests_a_matching_side():
    for take in (False, True):
        v = agreed(take=take)
        call = rule_card(Question(topic="cooperation"), v)["exchange"]
        assert call == dict(operation="take" if take else "give", stock=0 if take else 2,
                            target=2 if take else 1, receipt=2)
        assert "vigil.share" in jobs.from_view(v, "one", "room").legal
        v.watch.earshot.recent[0].target = 3
        assert not rule_card(Question(topic="cooperation"), v)["exchange"]
        assert "vigil.share" not in jobs.from_view(v, "one", "room").legal


def test_a_simple_human_request_and_answer_have_the_same_closed_meaning_for_both_readers():
    lexicon = vocabulary({})
    for key, variants in EXCHANGE.items():
        assert all(lexicon[text].intent == key for text in variants)
    v = agreed()
    ask, lay = v.watch.earshot.recent
    ask.words = "Can I have a spare bandage?"
    lay.words = "Одну могу отдать. Положу рядом"
    assert sharing.offer(v).operation == "give"


@pytest.mark.parametrize("take", [False, True])
@pytest.mark.parametrize("fault", [
    "wounded", "bystander", "partial", "blocked", "stranger", "distant", "expired", "overheard", "prior_day",
    "widened", "nonanswer", "quoted", "changed", "another_pile", "absent", "dawn", "unaddressed", "injury",
])
def test_stale_ambiguous_or_unsafe_requests_are_ineligible(take, fault):
    v = agreed(take=take)
    w = v.watch
    ask, lay = w.earshot.recent
    match fault:
        case "wounded": w.wounded = True
        case "bystander": w.earshot.self = 3
        case "partial": v.nearby.partial = True
        case "blocked": w.can_move = False
        case "stranger": v.nearby.people.add(**participant(10000))
        case "distant": v.nearby.people[0].at.x = 144
        case "expired": ask.age = 5.5; lay.age = 4.5
        case "overheard": ask.person = 3
        case "prior_day": ask.day = 0
        case "widened": lay.kind = "talk"
        case "nonanswer": lay.target = 3
        case "quoted": ask.words = "Он спросил " + ask.words
        case "changed": w.earshot.recent.add(number=3, day=1, kind="talk", person=1, target=2, words="Отбой")
        case "another_pile": v.nearby.sites.add(**item(113, "Bread"))
        case "absent": del v.nearby.people[:]
        case "dawn": w.stamp.phase = "ended"
        case "unaddressed": ask.target = 0
        case "injury": v.nearby.people.add(**participant(3, wounded=True))
    assert sharing.offer(v) is None


def test_no_last_or_wrong_supply_or_walking_to_an_unrelated_item():
    donor = agreed()
    donor.watch.inventory[0].count = 1
    assert sharing.offer(donor) is None
    recipient = agreed(take=True)
    for replacement in (item(126), item(count=2), item(name="Oil")):
        recipient.nearby.sites[0].CopyFrom(pb.Site(**replacement))
        assert sharing.offer(recipient) is None


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        async with asyncio.timeout(4):
            yield session
    finally:
        session.close()


async def show(guest, v):
    await observe(guest, players=4, earshot=v.watch.earshot, available=v.watch.available,
                  inventory=v.watch.inventory, nearby=dict(people=v.nearby.people, sites=v.nearby.sites))


async def test_hand_over_one_and_reject_replay_against_a_changed_stack(guest):
    v = agreed()
    v.watch.inventory[0].count = 3
    await show(guest, v)
    args = sharing.offer(v).model_dump()
    scheduler = SkillScheduler(guest, SkillRegistry.discover())
    task = asyncio.create_task(scheduler.run("vigil.share", args))
    cmd = await acknowledge(guest)
    assert cmd.kind == pb.ACTION_KIND_DROP and cmd.item == "Bandage" and cmd.slot == 1 and not cmd.whole_stack
    v.watch.inventory[0].count = 2
    await show(guest, v)
    r = await task
    assert r.status == "succeeded" and r.output["effect"] == "bandage_dropped"
    repeated = await scheduler.run("vigil.share", args)
    assert repeated.commands_sent == 0 and repeated.reason == "exchange_changed"


@pytest.mark.parametrize("received", ["Bandage", "Bread"])
async def test_take_checks_the_actual_inventory_change(guest, received):
    v = agreed(take=True)
    await show(guest, v)
    task = asyncio.create_task(SkillScheduler(guest, SkillRegistry.discover()).run(
        "vigil.share", sharing.offer(v).model_dump()))
    assert (await acknowledge(guest)).kind == pb.ACTION_KIND_PICKUP
    v.watch.inventory.add(**{**KIT, "item": received})
    del v.nearby.sites[:]
    await show(guest, v)
    r = await task
    if received == "Bandage":
        assert r.status == "succeeded" and r.output["effect"] == "bandage_collected"
    else:
        assert r.status == "failed" and r.reason == "exchange_unconfirmed"


async def test_never_retarget_when_a_third_party_picks_up_the_pile(guest):
    v = agreed(take=True, here=124)
    v.nearby.sites[0].at.x = 136
    v.watch.available.remove(pb.ACTION_KIND_PICKUP)
    await show(guest, v)
    task = asyncio.create_task(SkillScheduler(guest, SkillRegistry.discover()).run(
        "vigil.share", sharing.offer(v).model_dump()))
    assert (await acknowledge(guest)).destination.x == 136
    v.nearby.sites[0].at.x = 134
    await show(guest, v)
    r = await task
    assert r.reason == "destination_changed" and r.commands_sent == 2
    assert (await acknowledge(guest)).stop
