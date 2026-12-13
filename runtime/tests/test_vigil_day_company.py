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
