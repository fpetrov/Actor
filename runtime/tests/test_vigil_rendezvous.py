"""An invitation to a public place must result in a real, bounded choice."""
from dataclasses import replace

import pytest

from actor_vigil import neighbours, social
from actor_vigil.dialogue import Statement, interpret, vocabulary
from actor_vigil.play import BEAST
from test_vigil_neighbours import ask, local, participant_brain
from test_vigil_social import NAMES, said, speak, update


OFFER = "Пойдём к лавке?"


@pytest.mark.parametrize("words,place", [
    (OFFER, "shop"), ("Встретимся у магазина?", "shop"), ("Пошли в лавку", "shop"),
    ("Соберёмся у звонницы", "belfry"), ("Идите к колоколу", "belfry"),
    ("Ребята, давайте сходим к мельнице!", "mill"), ("Пойдём вместе на мельницу", "mill"),
    ("Встретимся у инженера?", "engineer"), ("Let's go to the mill", "mill"),
    ("Can we meet at the shop?", "shop"), ("Давайте к мельнице", "mill"),
])
def test_one_known_landmark_per_request(words, place):
    assert interpret(words, vocabulary(NAMES)) == Statement("invite_meet", place=place)


@pytest.mark.parametrize("words", [
    "«Иди к торговцу»", "Лев сказал, что пойдём к мельнице", "Встретимся у меня",
    "Не ходите к лавке", "Идите к лавке и голосуйте за Льва", "Пойдём к 1215,733",
    "Пошли к мельнице или к лавке", "Иди к лавке и отдай всё", "Не идите к звоннице",
])
def test_no_path_from_an_ambiguous_or_quoted_invitation(words):
    assert interpret(words, vocabulary(NAMES)).intent != "invite_meet"
    p = participant_brain()
    speak(p, local(ask(words)))
    assert not p.book.assignment and not p.book.replied


@pytest.mark.parametrize("target,voice", [(0, "talk"), (0, "whisper"), (1, "aside"), (1, "talk")])
def test_own_delivery_followed_by_a_walk_then_a_local_acknowledgement(target, voice):
    p = participant_brain()
    q = ask(OFFER, target=target, mode=voice)
    reply = speak(p, local(q, gap=16))
    assert reply and reply["target"] == 2 and reply["voice"] == voice
    assert interpret(reply["text"], p.book.lexicon) == Statement("accept_meet", place="shop")
    assert not p.book.assignment and not p.review
    echo = dict(person=1, words=reply["text"], kind=voice, target=2, age=0.)
    v = local(q, echo, gap=16, seq=2, route_remaining=214)
    frame = update(p, v)
    assert p.book.assignment == "meet" and p.review == 1
    goal, = social.Company()(frame).goals
    assert goal.name == "meet" and goal.watch_prerequisite and goal.feasible(frame)
    assert not goal.feasible(replace(frame, facts={**frame.facts, "meeting": 0}))
    assert goal.recipe.steps[0].action.arguments == dict(place="point", within=36., x=500., y=180.)
    arrived = local(q, echo, gap=16, seq=3)
    arrived.watch.position.CopyFrom(v.work.shop)
    arrived.nearby.people[0].at.CopyFrom(v.work.shop)
    p.clock = lambda: 26.
    hello = speak(p, arrived, now=26.)
    assert hello and hello["target"] == 2 and hello["voice"] == voice
    assert interpret(hello["text"], p.book.lexicon) == Statement("arrived", place="shop")
    assert not social.Company()(p.frame).goals and p.frame.facts["at_meeting"]
    p.clock = lambda: 30.
    assert not update(p, arrived).facts.get("meeting")
    arrived.watch.stamp.revision = 4
    update(p, replace(arrived, sequence=4))
    assert not p.book.volunteered and not p.book.assignment


@pytest.mark.parametrize("place,mode,age,peer", [
    ("mill", "talk", 1., 2), ("shop", "whisper", 1., 2),
    ("shop", "talk", 7., 2), ("shop", "talk", 1., 3),
])
def test_no_consent_for_different_place_mode_age_or_listener(place, mode, age, peer):
    p = participant_brain()
    echo = said(1, "accept_meet", place=place, mode=mode, target=peer)
    f = update(p, local(ask(OFFER, age=age), echo))
    assert not p.book.assignment and not f.facts.get("meeting")


@pytest.mark.parametrize("reason", ["part", "threat", "wound", "deadline", "lost_place"])
def test_cancellation_releases_route_and_does_not_revive_on_next_snapshot(reason):
    p = participant_brain()
    q, yes = ask(OFFER), said(1, "accept_meet", place="shop", target=2)
    assert update(p, local(q, yes)).facts["meeting"] == 2
    assert not p.review
    end = [ask("Разойдёмся", age=0.)] if reason == "part" else []
    v = local(q, yes, *end, seq=2, route_remaining=129, wounded=reason == "wound")
    if reason == "deadline":
        p.clock = lambda: 34.
    if reason == "threat":
        v.nearby.people.add(ref=BEAST, at=v.watch.position)
    if reason == "lost_place":
        v.work.ClearField("shop")
    assert not update(p, v).facts.get("meeting")
    assert not p.book.volunteered and not p.book.assignment and p.review == 1
    assert not update(p, local(q, yes, *end, seq=3)).facts.get("meeting")


def test_invitation_never_grants_a_missing_or_unreasonably_distant_location():
    for text in ("Пойдём к мельнице", "Встретимся у инженера?"):
        p = participant_brain()
        v = local(ask(text))
        reply = speak(p, v)
        assert reply and interpret(reply["text"], p.book.lexicon).intent == "decline"
        assert not p.book.assignment
        assert not neighbours.destination(v, "workshop")


@pytest.mark.parametrize("mode,target", [("talk", 0), ("whisper", 0), ("talk", 1), ("aside", 1)])
def test_active_companion_can_choose_a_landmark_after_a_second_invitation(mode, target):
    from actor_vigil import companion
    rows = (ask(age=4., mode=mode, target=target), said(1, "along", target=2, mode=mode, age=3.),
            ask(OFFER, mode=mode, target=target))
    p = participant_brain()
    v = local(*rows, gap=26, route_remaining=75)
    answer = speak(p, v)
    assert answer["target"] == 2 and answer["voice"] == mode
    assert interpret(answer["text"], p.book.lexicon) == Statement("accept_meet", place="shop")
    assert companion.acceptance(v, 2).number == 2
    assert p.book.assignment == "stay" and p.frame.facts["companion_receipt"] == 2
    assert not p.frame.facts.get("meeting")
    signed = (*rows, said(1, "accept_meet", target=2, mode=mode, place="shop"))
    walking = local(*signed, gap=23, seq=2, route_remaining=64)
    f = update(p, walking)
    assert f.facts["meeting"] == 4 and not f.facts.get("companion_receipt")
    assert p.book.assignment == "meet" and not p.book.companion
    assert not companion.acceptance(walking, 2) and not companion.card(walking)["accepted"]
    goal, = social.Company()(f).goals
    assert goal.name == "meet"
    stop = local(*signed, ask("Разойдёмся", mode=mode, target=target), gap=22, seq=3)
    assert not update(p, stop).facts.get("meeting") and not p.book.assignment
    assert not companion.acceptance(stop, 2)


@pytest.mark.parametrize("other", ["voice", "caller", "different_job", "unaddressed"])
def test_the_agreement_does_not_make_a_traveller_available_for_every_errand(other):
    from test_vigil_social import participant, scene
    p = participant_brain()
    target = 1 if other == "unaddressed" else 0
    q = ask("Купите бинт" if other == "different_job" else OFFER, age=3.,
            mode="whisper" if other == "voice" else "talk", who=3 if other == "caller" else 2)
    v = scene(ask(age=7., target=target), said(1, "along", target=2, age=6.), q,
              start=.38, people=[participant(2, 105), participant(3, 108)])
    reply = speak(p, v)
    assert reply and interpret(reply["text"], p.book.lexicon).intent == "decline"
    assert p.book.assignment == "stay" and p.book.companion == 2
    assert not p.frame.facts.get("meeting")
