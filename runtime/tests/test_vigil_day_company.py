"""A daylight commitment should not be a test for the hidden role."""
import pytest

from actor_vigil import companion, pb, social
from actor_vigil.dialogue import interpret
from test_vigil_neighbours import ask, local, participant_brain
from test_vigil_social import KIT, said, speak, update

ROLES = ("villager", "werewolf", "vampire")


def busy_square(*rows, role, **options):
    view = local(*rows, role=role, **options)
    # A private objective competes with the accepted trip. Neither
    # the traveller nor the caller is asked to reveal it.
    view.nearby.sites.add(kind="rune", at={"x": 300, "y": 117})
    view.work.order.destination.CopyFrom(view.work.shop)
    return view


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("target", [0, 1])
@pytest.mark.parametrize("text,intent,goal", [
    ("Давайте вместе ходить", "along", "accompany"),
    ("Пойдём к лавке?", "accept_meet", "meet"),
    ("Сходите за бинтом", "accept_kit", "pledged_kit"),
    ("Выполни заказ", "accept_order", "pledged_order"),
])
def test_a_daytime_acceptance_means_a_real_task_for_all_roles(role, target, text, intent, goal):
    p = participant_brain()
    request = ask(text, target=target)
    answer = speak(p, busy_square(request, role=role))
    assert answer and answer["voice"] == "talk" and answer["target"] == 2
    assert interpret(answer["text"], p.book.lexicon).intent == intent
    plan = social.Company()
    assert not p.book.assignment and not any(g.name == goal for g in plan(p.frame).goals)
    echo = dict(person=1, words=answer["text"], kind=answer["voice"], target=2, age=.01)
    f = update(p, busy_square(request, echo, role=role, seq=2, route_remaining=87))
    goals = plan(f).goals
    assert p.review and any(g.name == goal and g.feasible(f) for g in goals)
    assert max(goals, key=lambda g: g.priority).name == goal


@pytest.mark.parametrize("role", ROLES[1:])
@pytest.mark.parametrize("end", ["part", "danger", "late", "gone", "night", "change"])
def test_a_marked_traveller_can_go_back_to_their_own_plan(role, end):
    p = participant_brain()
    invite, echo = ask(), said(1, "along", target=2)
    view = busy_square(invite, echo, role=role)
    f = update(p, view)
    assert social.Company()(f).goals[0].name == "accompany"
    leg = companion.Follow(view, 2, 2, p.clock)
    assert leg(view)
    extra = {"part": [ask("Разойдёмся", age=0)], "danger": [said(2, "danger")]}.get(end, [])
    v = busy_square(invite, echo, *extra, role=role, seq=2, changing=end == "change",
                    phase="night" if end == "night" else "day")
    if end == "gone":
        v.nearby.ClearField("people")
    if end == "late":
        p.clock = lambda: 33.
        v.watch.earshot.recent[1].age = 13
        v.watch.earshot.recent[0].age = 13.8
    frame = update(p, v)
    assert not frame.facts.get("companion_receipt")
    assert "accompany" not in {g.name for g in social.Company()(frame).goals}
    if end != "late":
        assert not leg(v)
    if end not in ("night", "change"):
        assert "attune" in {g.name for g in social.Company()(frame).goals}


@pytest.mark.parametrize("role", ROLES[1:])
def test_accepted_cover_has_a_deadline_even_if_the_order_remains_incomplete(role):
    p = participant_brain()
    request, echo = ask("Выполни заказ"), said(1, "accept_order", target=2)
    f = update(p, busy_square(request, echo, role=role))
    plan = social.Company()
    goal = plan(f).goals[0]
    assert goal.name == "pledged_order"
    p.clock = lambda: 35.
    later = update(p, busy_square(request, echo, role=role, seq=2))
    assert not goal.feasible(later) and not p.book.assignment and not p.book.finished
    assert plan(later).goals[0].name == "attune"


@pytest.mark.parametrize("role", ROLES[1:])
def test_an_actual_purchase_can_be_announced_to_the_caller(role):
    p = participant_brain()
    request = ask("Купи бинт")
    line = speak(p, busy_square(request, role=role))
    assert interpret(line["text"], p.book.lexicon).intent == "accept_kit"
    echo = dict(person=1, words=line["text"], kind=line["voice"], target=2)
    update(p, busy_square(request, echo, role=role, seq=2))
    p.clock = lambda: 21.
    update(p, busy_square(request, echo, role=role, inventory=[KIT], seq=3))
    assert not p.book.assignment and p.book.finished
    p.clock = lambda: 23.
    answer = speak(p, busy_square(request, echo, role=role, inventory=[KIT], seq=4), 23.)
    assert answer and interpret(answer["text"], p.book.lexicon).intent == "kit_done"


@pytest.mark.parametrize("number", [2, 3, 4])
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("target", [0, 1])
def test_a_daylight_walk_cannot_identify_the_hidden_role_by_table_size(number, role, target):
    p = participant_brain()
    request = ask(target=target)

    def square(*rows):
        v = busy_square(*rows, role=role, seq=len(rows))
        del v.watch.earshot.participants[number:]
        v.watch.players = number
        return v

    reply = speak(p, square(request))
    assert reply and interpret(reply["text"], p.book.lexicon).intent == "along"
    prior = p.book.risk(2)
    frame = update(p, square(request, said(1, "along", target=2)))
    assert social.Company()(frame).goals[0].name == "accompany"
    # Accepting a short walk does not become evidence of innocence.
    assert p.book.risk(2) == prior
    if role == "villager":
        assert prior == pytest.approx(1 / (number - 1))


@pytest.mark.parametrize("number", [2, 3])
@pytest.mark.parametrize("cue", ["night", "sight", "claim"])
def test_the_small_table_concession_does_not_extend_to_night_or_real_evidence(number, cue):
    p = participant_brain()
    lines = [ask(), said(1, "along", target=2)]
    if cue == "sight":
        lines.append(said(2, "", mode="sight_rune"))
    elif cue == "claim":
        lines.append(said(2, "report", 1))
    view = busy_square(*lines, role="villager", phase="night" if cue == "night" else "day")
    del view.watch.earshot.participants[number:]
    view.watch.players = number
    frame = update(p, view)
    assert not frame.facts["companion_receipt"]
    assert not any(g.name == "accompany" for g in social.Company()(frame).goals)


@pytest.mark.parametrize("role", ROLES)
def test_the_owner_and_role_of_a_daylight_walk_cannot_change_between_observations(role):
    lines = ask(), said(1, "along", target=2)
    view = busy_square(*lines, role=role)
    following = companion.Follow(view, 2, 2, lambda: 1.)
    for new_role in ROLES:
        assert following(busy_square(*lines, role=new_role, seq=2)) == (role == new_role)


@pytest.mark.parametrize("role", ROLES[1:])
@pytest.mark.parametrize("cause", ["alert", "late", "patient"])
def test_abandon_cover_during_a_journey_not_just_at_the_next_decision(role, cause):
    p = participant_brain()
    lines = [ask("Купи бинт"), said(1, "accept_kit", target=2)]
    f = update(p, busy_square(*lines, role=role))
    actual = social.Company()(f).goals[0]
    assert p.review == 0 and actual.watch_prerequisite
    if cause == "late":
        p.clock = lambda: 33.
    elif cause == "alert":
        lines.append(said(2, "danger"))
    v = busy_square(*lines, role=role, seq=2, route_remaining=79)
    if cause == "patient":
        v.nearby.people[0].wounded = True
    after = update(p, v)
    assert p.review == 1 and not actual.feasible(after)
    assert not p.book.finished
    again = busy_square(*lines, role=role, seq=3, route_remaining=62)
    if cause == "patient":
        again.nearby.people[0].wounded = True
    update(p, again)
    assert p.review == 1


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("target", [0, 1])
@pytest.mark.parametrize("condition,expected", [
    ("no_money", "decline"), ("stocked", "ready"), ("no_space", "decline"),
    ("no_shop", "decline"), ("free", "accept_kit")])
def test_a_private_request_does_not_bypass_the_capacity_check(role, target, condition, expected):
    p = participant_brain()
    offer = ask("Купи бинт", target=target, mode="aside" if target else "talk")
    view = busy_square(offer, role=role)
    if condition == "no_money":
        view.watch.coins = 0
    elif condition == "stocked":
        view.watch.inventory.add(**KIT)
    elif condition == "no_space":
        for slot in range(1, 6):
            view.watch.inventory.add(slot=slot, item="Oil", count=1)
    elif condition == "no_shop":
        view.work.ClearField("shop")
    response = speak(p, view)
    assert response and response["voice"] == offer["kind"]
    assert interpret(response["text"], p.book.lexicon).intent == expected


@pytest.mark.parametrize("role", ROLES[1:])
def test_keep_a_bell_promise_after_finishing_the_private_task(role):
    p = participant_brain()
    assignment = [ask("Созовите сход"), said(1, "accept_bell", target=2)]
    def current(seq, *, runes=3, clock=.59, near=False, available=False, **options):
        v = busy_square(*assignment, seq=seq, role=role, runes=runes, **options)
        v.watch.clock = clock
        if near:
            v.watch.position.CopyFrom(v.work.belfry)
        if available:
            v.watch.bell_open = True
            v.watch.available.append(pb.ACTION_KIND_RING)
        return update(p, v)
    plan = social.Company(convene=True)
    assert plan(current(1, runes=2)).goals[0].name == "attune"
    assert plan(current(2)).goals[0].name == "keep_promise"
    assert not plan(current(3, near=True)).goals
    at_bell = current(4, near=True, available=True, clock=.63)
    ring, = plan(at_bell).goals
    assert ring.name == "convene" and ring.transition and ring.feasible(at_bell)
    assert not social.Company(convene=False)(at_bell).goals
    current(5, phase="discussion", clock=.63)
    after = current(6, clock=.64)
    assert after.facts["met_today"] and not plan(after).goals


@pytest.mark.parametrize("target,voice", [(0, "talk"), (0, "whisper"), (1, "talk"), (1, "whisper"), (1, "aside")])
def test_an_accepted_altar_watch_reconsiders_the_old_route_once_and_releases_on_expiry(target, voice):
    p = participant_brain()
    def view(*rows, seq):
        return busy_square(*rows, role="villager", seq=seq, gap=20, route_remaining=180)
    request = ask("Проверьте алтари", target=target, mode=voice)
    answer = speak(p, view(request, seq=1))
    assert answer and answer["voice"] == voice and answer["target"] == 2
    assert interpret(answer["text"], p.book.lexicon).intent == "accept_watch"
    assert not p.book.assignment and not p.review
    echo = dict(person=1, words=answer["text"], kind=voice, target=2, age=.01)
    for seq in (2, 3):
        frame = update(p, view(request, echo, seq=seq))
        assert p.review == 1 and p.book.volunteered.number == 2
        assert max(social.Company()(frame).goals, key=lambda g: g.priority).name == "observe"
    expired = view(request, echo, seq=4)
    expired.watch.clock = .49
    frame = update(p, expired)
    assert not p.book.assignment and not p.book.volunteered and p.review == 1
    assert all(g.name != "observe" for g in social.Company()(frame).goals)


@pytest.mark.parametrize("text", ["Проверьте алтари", "Пойдём вместе?", "Купи бинт", "Созови сход"])
def test_addressed_offer_allows_an_ack_before_starting_other_work(text):
    p = participant_brain()
    old = ask(text, age=.02, target=1)
    f = update(p, busy_square(old, role="villager"))
    assert f.facts["awaiting_reply"] and not social.Company()(f).goals
    assert not p.review and not p.book.assignment
    p.book.replied.add(1)
    p.clock = lambda: 20.24
    f = update(p, busy_square(old, role="villager", seq=2))
    assert f.facts["awaiting_reply"] and not p.review
    p.clock = lambda: 21.
    assert not p._expire(f).facts["awaiting_reply"]


def altar_visit(*, target=1, role="villager", number=1, by=38, **options):
    v = busy_square(ask("Проверьте алтари", target=target), said(1, "accept_watch", target=2),
                    role=role, seq=number, **options)
    site = v.nearby.sites[0].at
    site.x, site.y = 100+by, 100
    return v


@pytest.mark.parametrize("target", [1, 0])
def test_volunteer_looks_for_collectors_then_returns_to_their_own_task(target):
    p = participant_brain()
    def visit(seq, by=38):
        return update(p, altar_visit(target=target, number=seq, by=by))
    first = visit(1, 110)
    assert social.urgency(first) >= 32 and not first.facts.get("at_altar")
    p.clock = lambda: 21.
    near = visit(2)
    assert near.facts["at_altar"] and social.wake(near) != social.wake(first)
    assert not social.Company()(near).goals and social.Company()(near).wait_reason == "lookout"
    p.clock = lambda: 24.49
    near = visit(3)
    assert near.facts["at_altar"] and not social.Company()(near).goals
    p.clock = lambda: 24.5
    released = p._expire(near)
    assert not released.facts["at_altar"] and social.Company()(released).goals
    assert not visit(4).facts.get("at_altar") and not p.book.assignment and not p.book.volunteered


@pytest.mark.parametrize("cause", ["sighting", "left", "partial", "injury", "urgent", "stone_gone", "night"])
def test_altar_breaks_on_evidence_or_unsafe_contact(cause):
    p = participant_brain()
    assert update(p, altar_visit()).facts["at_altar"]
    v = altar_visit(number=2)
    if cause == "sighting":
        v.watch.earshot.recent.add(day=1, number=3, person=2, kind="sight_rune")
    elif cause == "left":
        v.nearby.sites[0].at.x += 36
    elif cause == "urgent":
        v.nearby.people[0].wounded = True
        v.watch.inventory.add(**KIT)
    elif cause == "partial":
        v.nearby.partial = True
    elif cause == "injury":
        v.watch.wounded = True
    elif cause == "stone_gone":
        del v.nearby.sites[:]
    else:
        for obs in (v.watch, v.work, v.nearby, v.council):
            obs.stamp.phase = "night"
    f = update(p, v)
    assert not f.facts.get("at_altar") and not p.book.assignment
    if cause == "sighting":
        assert p.book.direct
    if cause == "urgent":
        assert max(social.Company()(f).goals, key=lambda goal: goal.priority).name == "approach"


@pytest.mark.parametrize("intent", ["accept_kit", "decline"])
@pytest.mark.parametrize("target", [0, 1])
def test_delivered_answer_during_reconnect_only_releases_the_same_invitation(intent, target):
    # No local pending draft or replied set in this first observation.
    def observing(*rows):
        return update(participant_brain(), busy_square(*rows, role="villager")).facts
    request = ask("Купи бинт", age=.12, target=target)
    answer = said(1, intent, age=.04, target=2)
    assert not observing(request, answer)["awaiting_reply"]
    assert observing(request, {**answer, "kind": "whisper"})["awaiting_reply"]
    assert observing(request, {**answer, "target": 3})["awaiting_reply"]
    assert observing(request, answer, ask("Пойдём вместе?", age=.01, target=1))["awaiting_reply"]


@pytest.mark.parametrize("mode", ["partners", "combined", "equipped", "standby"])
def test_a_partner_uses_a_single_three_second_guard_even_on_the_last_frame(mode):
    p = social.Perspective(clock=lambda: 20., conduct=mode)
    f = update(p, altar_visit())
    assert f.facts["guard_s"] == 3 and social.Company()(f).wait_reason == "guard"
    p.clock = lambda: 23.
    expired = p._expire(f)
    assert not expired.facts["guard_s"] and not expired.facts["assignment"]
    assert social.Company()(expired).goals
    assert not update(p, altar_visit(number=2)).facts["assignment"]
