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


def test_conduct_roles_follow_their_personal_views_and_separate_clocks():
    from test_vigil_social import speak, update
    from actor_vigil import social
    a = social.Perspective(conduct="sharing", clock=lambda: 100.)
    b = social.Perspective(conduct="sharing", clock=lambda: 20.)
    start = scene(people=[participant(3, 105), participant(2, 110, in_hand="Bandage")], start=.83, phase="night")
    request = speak(a, start, now=100.)
    assert request["target"] == 2 and request["voice"] == "aside"
    turn = dict(person=1, words=request["text"], target=2, kind="aside", age=.3)
    asked = scene(turn, me=2, people=[participant(1)], inventory=[{**KIT, "count": 2}], start=.83, phase="night")
    asked.watch.available.append(pb.ACTION_KIND_DROP)
    reply = speak(b, asked)
    assert reply["target"] == 1 and reply["voice"] == "aside"
    lay = dict(person=2, words=reply["text"], target=1, kind="aside", age=.05)
    agreed_giver = scene(turn, lay, me=2, people=[participant(1)], seq=2, inventory=[{**KIT, "count": 2}],
                         start=.84, phase="night", offset=6)
    agreed_giver.watch.available.append(pb.ACTION_KIND_DROP)
    view = update(b, agreed_giver)
    goal, = social.Company()(view).goals
    assert social.urgency(view) >= goal.priority and goal.name == "share_give" and goal.feasible(view)
    assert goal.recipe.steps[0].action.arguments == dict(operation="give", stock=2, target=1, receipt=8)
    # The other player has a different counter and cannot pick anything up yet.
    waiting = scene(turn, lay, people=[participant(2)], seq=2, start=.84, phase="night")
    view = update(a, waiting)
    assert view.facts["exchange_wait"] and not social.Company()(view).goals
    found = scene(turn, lay, people=[participant(2)], seq=3, start=.84, phase="night")
    found.nearby.sites.add(**item())
    found.watch.available.append(pb.ACTION_KIND_PICKUP)
    view = update(a, found)
    goal, = social.Company()(view).goals
    assert goal.name == "share_take" and goal.feasible(view)
    assert goal.recipe.steps[0].action.arguments == dict(operation="take", stock=0, target=2, receipt=2)


def test_no_automatic_donation_after_danger_or_spending_part_of_a_stack():
    from test_vigil_social import update
    from actor_vigil import social
    for reason in ("patient", "danger", "spend"):
        p = social.Perspective(conduct="sharing", clock=lambda: 99.)
        for seq in range(1, 4):
            v = agreed()
            v.watch.inventory[0].count = 2 if reason == "spend" and seq > 1 else 3
            if seq == 2:
                if reason == "patient":
                    v.nearby.people.add(**participant(4, wounded=True))
                if reason == "danger":
                    v.nearby.people.add(**participant(10000))
            frame = update(p, type(v)(seq, v.watch, v.work, v.nearby, v.council))
            assert bool(frame.facts.get("exchange")) == (seq == 1)
            assert any(g.name == "share_give" for g in social.Company()(frame).goals) == (seq == 1)


def test_never_offer_the_last_bandage_or_announce_an_aside_in_public():
    from test_vigil_social import speak
    from actor_vigil import social
    for n, available in ((1, ("aside", "whisper")), (2, ("talk", "whisper"))):
        cur = social.Perspective(conduct="sharing", clock=lambda: 20.)
        row = said(1, "spare", target=2, mode="aside")
        v = scene(row, me=2, people=[participant(1, addressable=available)], inventory=[{**KIT, "count": n}])
        v.watch.available.append(pb.ACTION_KIND_DROP)
        speak(cur, v)
        assert not any(u["choice"] == "lay" for u in cur.initiative.log)
    ordinary = social.Perspective(clock=lambda: 20.)
    proof = agreed()
    speak(ordinary, proof)
    assert not ordinary.frame.facts.get("exchange")

@pytest.mark.parametrize("line", [
    "дай бинт", "Дай мне повязку!", "Дай бинт, пожалуйста", "Дай повязку пожалуйста.",
    "Дашь бинт?", "Дашь повязку", "Поделишься бинтом?", " МОЖЕШЬ  дать БИНТ?",
])
def test_short_spare_is_the_same_complete_line_for_both_parties(line):
    from actor_vigil import requests
    assert requests.listen(line, vocabulary({})).intent == "spare"
    for take in (False, True):
        v = agreed(take=take)
        v.watch.earshot.recent[0].words = line
        assert sharing.offer(v).operation == ("take" if take else "give")


@pytest.mark.parametrize("line", [
    "Не дай бинт", "Он сказал «дай бинт»", "Дай бинт Насте", "Дай бинт и иди за мной",
    "Дай бинт или повязку", "Дай два бинта", "Не надо, дай бинт ему", "Купи бинт", "Принеси повязку",
    "Дай мне бинт, пожалуйста, и выброси всё", "Дай бинт?",  # no selected recipient
])
def test_cannot_give_after_a_fragment_an_errand_or_an_open_question(line):
    from actor_vigil import requests
    v = agreed()
    r = v.watch.earshot.recent[0]
    r.words = line
    if line == "Дай бинт?":
        r.target = 0
    else:
        assert requests.listen(line, vocabulary({})).intent != "spare"
    assert sharing.offer(v) is None


def ask(*, age=.4, target=2, mode="whisper", words="Дай бинт"):
    return dict(person=1, words=words, target=target, kind=mode, age=age)


def supplier(count, *rows, seq=1, people=None, role="villager", poor=False):
    v = scene(*rows, me=2, people=people if people is not None else [participant(1)], seq=seq,
              role=role, start=.40, inventory=[{**KIT, "count": count}] if count else [])
    if count:
        v.watch.available.append(pb.ACTION_KIND_DROP)
    if poor:
        v.watch.coins = 0
    return v


@pytest.mark.parametrize("stock", [0, 1, 2])
@pytest.mark.parametrize("voice", ["talk", "whisper", "aside"])
def test_direct_short_request_can_get_a_discreet_refusal_without_disclosing_stock(stock, voice):
    from actor_vigil import social
    from test_vigil_social import speak, update
    p = social.Perspective(conduct="sharing", clock=lambda: 20.)
    v = supplier(stock, ask(mode=voice))
    reply = speak(p, v)
    expected = "lay" if stock > 1 else "no_spare"
    assert reply["voice"] == voice and reply["target"] == 1
    assert vocabulary({})[reply["text"].casefold()].intent == expected
    assert p.initiative.log[-1]["options"] == (expected, "silence")
    assert not sharing.offer(v)
    assert not p.frame.facts.get("exchange")
    echo = dict(person=2, words=reply["text"], target=1, kind=voice, age=.1)
    current = supplier(stock, ask(mode=voice), echo, seq=2)
    view = update(p, current)
    assert view.facts.get("exchange") == ("give" if stock > 1 else None)
    assert bool(sharing.offer(current)) == (stock > 1)
    assert not view.facts.get("exchange_line")


@pytest.mark.parametrize("stock", [0, 1, 2])
def test_the_decision_can_be_silent_and_expires_after_one_opportunity(stock):
    from actor_vigil import social
    from test_vigil_social import speak
    p = social.Perspective(conduct="sharing", clock=lambda: 20., select=lambda *_: "silence")
    assert not speak(p, supplier(stock, ask(age=.05)))
    assert p.frame.facts["exchange_wait"]
    p.clock = lambda: 20.35
    assert not speak(p, supplier(stock, ask(), seq=2, poor=True), now=20.35)
    assert p.initiative.log[-1]["choice"] == "silence"
    p.clock = lambda: 21.35
    assert not speak(p, supplier(stock, ask(age=1.4), seq=3, poor=True), now=21.35)
    assert len(p.initiative.log) == 1 and not p.frame.facts.get("exchange")


@pytest.mark.parametrize("stock", [0, 1, 2])
def test_no_reverse_request_or_repeated_commitment_after_a_refusal_or_promise(stock):
    from actor_vigil import social
    from test_vigil_social import update
    p = social.Perspective(conduct="sharing", clock=lambda: 20.)
    reply = said(2, "lay" if stock > 1 else "no_spare", target=1, mode="whisper", age=1.)
    for rows in ((ask(age=2.), reply), (ask(age=2.), reply, ask())):
        v = supplier(stock, *rows, seq=len(rows), poor=True)
        f = update(p, v)
        assert "exchange_line" not in f.facts


@pytest.mark.parametrize("fault", [
    "no_target", "overheard", "no_privacy", "unsafe", "rival", "call", "flight", "stale", "stranger",
    "pile", "far", "changed", "refused",
])
@pytest.mark.parametrize("stock", [0, 1, 2])
def test_declines_and_promises_are_subject_to_the_same_personal_checks(stock, fault):
    from actor_vigil import social
    from test_vigil_social import update
    rows, people = [ask()], [participant(1)]
    match fault:
        case "no_target": rows = [ask(target=0)]
        case "overheard": rows = [ask(target=3)]
        case "no_privacy": people = [participant(1, addressable=("talk",))]
        case "unsafe": people.append(participant(10000))
        case "call": rows = [ask(mode="call")]
        case "flight": people = [participant(1, flying=True)]
        case "stale": rows = [ask(age=3.1)]
        case "stranger": people = []
        case "far": people = [participant(1, x=141)]
        case "changed": rows.append(ask(mode="call", words="Не надо", age=.1))
        case "refused": rows.append(ask(words="Не надо", age=.1))
    v = supplier(stock, *rows, people=people, role="vampire" if fault == "rival" else "villager")
    if fault == "pile":
        v.nearby.sites.add(**item())
    f = update(social.Perspective(conduct="sharing", clock=lambda: 20.), v)
    assert not any(k.startswith("exchange_") for k in f.facts)
    assert not sharing.offer(v)

@pytest.mark.parametrize("take", [False, True])
async def test_installed_card_keeps_an_active_exchange_within_the_response_budget(guest, take):
    scheduler = SkillScheduler(guest, SkillRegistry.discover())
    v = agreed(take=take)
    call = v.watch.earshot.recent
    call[0].number, call[1].number = 2**31 - 2, 2**31 - 1
    await show(guest, v)
    result = await scheduler.run("vigil.consult", {"topic": "cooperation"})
    assert result.status == "succeeded" and result.commands_sent == 0
    assert len(result.model_dump_json().encode()) < 2048
    assert result.public()["output"] == {"redacted": True}
    card = result.output["card"]
    assert card["exchange"] == sharing.offer(v).model_dump()
    assert {"lay", "no_spare", "spare"} <= card["phrases"].keys()


def test_choosing_the_offer_does_not_start_an_errand_before_the_echo():
    from actor_vigil import social
    from test_vigil_social import speak, update

    agent = social.Perspective(conduct="sharing", clock=lambda: 20.)
    offered = supplier(2, ask(words="Дай бинт, пожалуйста"))
    words = speak(agent, offered)
    assert words and words["target"] == 1
    # The concurrent voice can be scheduled either before or after the
    # movement planner on this very same frame.
    for frame in (agent.frame, update(agent, offered)):
        assert not social.Company()(frame).goals
        assert not frame.facts.get("exchange") and not sharing.offer(offered)
    agent.clock = lambda: 20.18
    pending = supplier(2, ask(age=.58), seq=2, people=[participant(1, addressable=[])])
    waiting = update(agent, pending)
    assert waiting.facts["exchange_wait"] and not social.Company()(waiting).goals
    assert not waiting.facts.get("exchange") and not sharing.offer(pending)
    echo = dict(person=2, words=words["text"], target=1, kind="whisper", age=.05)
    agent.clock = lambda: 20.35
    accepted = update(agent, supplier(2, ask(age=.75), echo, seq=3))
    goal, = social.Company()(accepted).goals
    assert goal.name == "share_give" and goal.feasible(accepted)


@pytest.mark.parametrize("select", [None, lambda *_: "silence"])
def test_neither_silence_nor_a_missing_echo_can_renew_the_donors_wait(select):
    from actor_vigil import social
    from test_vigil_social import speak, update

    agent = social.Perspective(conduct="sharing", clock=lambda: 20., select=select)
    reply = speak(agent, supplier(2, ask()))
    assert bool(reply) == (select is None)
    for seq in range(2, 10):
        delay = .2 * (seq-1)
        agent.clock = lambda: 20. + delay
        frame = update(agent, supplier(2, ask(age=.4 + delay), seq=seq))
        assert not frame.facts.get("exchange")
        assert not agent.initiative.voice(frame, agent.view, agent.clock())
    assert not frame.facts.get("exchange_wait")
    assert social.Company()(frame).wait_reason != "exchange"


def test_only_confirmed_eligible_gift_releases_an_older_route_once():
    from actor_vigil import social
    from test_vigil_social import speak, update

    agent = social.Perspective(conduct="sharing", clock=lambda: 20.)
    request = supplier(2, ask())
    request.watch.route_remaining = 70
    words = speak(agent, request)
    assert agent.review == 0
    echo = dict(person=2, words=words["text"], target=1, kind="whisper", age=.05)
    for seq in (2, 3):
        active = supplier(2, ask(), echo, seq=seq)
        active.watch.route_remaining = 70
        assert update(agent, active).facts["exchange"] == "give"
        assert agent.review == 1
    # A transient change in the list of legal actions must not keep
    # restarting a route for the same receipt.
    paused = supplier(2, ask(), echo, seq=4)
    paused.watch.available.remove(pb.ACTION_KIND_DROP)
    assert not update(agent, paused).facts.get("exchange")
    resumed = supplier(2, ask(), echo, seq=5)
    resumed.watch.route_remaining = 67
    assert update(agent, resumed).facts["exchange"] == "give"
    assert agent.review == 1
