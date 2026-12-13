"""Brief pauses belong only to the traveller who actually said hello."""
import pytest

from actor_vigil import social
from actor_vigil.neighbours import delay
from test_vigil_neighbours import ask, local, participant_brain
from test_vigil_social import participant, said, scene, update


def greeting(mode="talk", target=0, age=.2):
    return (ask("Привет!", mode=mode, target=target, age=age+.6),
            said(1, "hello", target=2, mode=mode, age=age))


@pytest.mark.parametrize("mode,target", [("talk", 0), ("aside", 1), ("whisper", 0)])
def test_an_acknowledged_answer_gives_time_to_type_and_expires_even_on_a_cached_frame(mode, target):
    p = participant_brain()
    v = local(*greeting(mode, target), gap=20, route_remaining=160)
    assert social.Company()(update(p, v)).wait_reason == "conversation" and p.review == 1
    p.clock = lambda: 23.
    assert update(p, v).facts["awaiting_reply"] and p.review == 1
    p.clock = lambda: 25.
    assert not update(p, v).facts["awaiting_reply"] and p.review == 1


@pytest.mark.parametrize("case", [
    "no_echo", "wrong_target", "wrong_voice", "overheard", "unrelated", "late", "council", "far", "night",
])
def test_no_pause_on_a_forged_or_unrelated_greeting(case):
    q, reply = greeting()
    rows = [q, reply]
    if case == "no_echo":
        rows = [q]
    elif case == "wrong_target":
        reply["target"] = 3
    elif case == "wrong_voice":
        reply["kind"] = "aside"
    elif case == "overheard":
        q["target"] = 3
    elif case == "unrelated":
        q["words"] = "Что делаешь?"
    elif case == "late":
        q["age"] = 10
    elif case == "council":
        q["kind"] = reply["kind"] = "council"
    v = local(*rows, gap=108 if case == "far" else 24, route_remaining=74,
              phase="night" if case == "night" else "day")
    p = participant_brain()
    update(p, v)
    assert not p.conversation.listening(20.) and not p.review


@pytest.mark.parametrize("change", ["wound", "danger", "patient", "part", "missing", "partial", "too_late", "busy"])
def test_danger_or_breaking_contact_ends_the_pause_irreversibly(change):
    p = participant_brain()
    rows = greeting()
    assert update(p, local(*rows)).facts["awaiting_reply"]
    p.clock = lambda: 21.
    v = local(*rows, *([ask("Разойдёмся", age=0)] if change == "part" else []), seq=2)
    if change == "wound":
        v.watch.wounded = True
    elif change == "danger":
        v.nearby.people.add(ref=10000, at=v.watch.position)
    elif change == "patient":
        v.nearby.people.add(ref=3, wounded=True, at=v.watch.position)
    elif change == "missing":
        del v.nearby.people[:]
    elif change == "partial":
        v.nearby.partial = True
    elif change == "too_late":
        v.watch.clock = .60
    elif change == "busy":
        v.work.puzzle.SetInParent()
    assert not update(p, v).facts.get("awaiting_reply")
    assert not update(p, local(*rows, seq=3)).facts.get("awaiting_reply")


@pytest.mark.parametrize("mode,age,follow,first", [
    ("talk", 3., "Купите бинт", True), ("talk", 3., "Как дела?", True),
    ("talk", 3., "Пойдём вместе?", True), ("talk", 3., "Что думаете?", False),
    ("talk", 6., "Как дела?", False), ("aside", 3., "Как дела?", False),
])
def test_only_a_matching_exchange_can_take_priority_for_one_follow_up(mode, age, follow, first):
    rows = greeting(mode, 1 if mode == "aside" else 0, age)
    p = participant_brain()
    v = scene(*rows, ask(follow, age=.1), people=[participant(2), participant(3)])
    update(p, v)
    # A private answer is not used to rank speakers on a public channel.
    early = first or mode == "aside"
    assert delay(p.book, v, p.book.turns[-1]) == pytest.approx(.38 if early else 1.01)


@pytest.mark.parametrize("voice,first", [("talk", True), ("aside", False), ("whisper", False)])
def test_hearing_someones_private_greeting_does_not_grant_priority_in_public(voice, first):
    rows = [ask("Привет", mode=voice, age=4, target=3 if voice == "aside" else 0),
            said(3, "hello", target=2, mode=voice, age=3), ask("Как дела?", age=.1)]
    p = participant_brain()
    v = scene(*rows, me=3, people=[participant(1), participant(2)])
    update(p, v)
    assert delay(p.book, v, p.book.turns[-1]) == pytest.approx(.38 if first else 1.01)


def test_only_the_next_question_belongs_to_the_greeting():
    p = participant_brain()
    v = scene(*greeting(age=3), ask("Как дела?", age=2), ask("Купите бинт", age=.1),
              people=[participant(2), participant(3)])
    update(p, v)
    assert not p.conversation.listening(20.)
    assert delay(p.book, v, p.book.turns[-1]) == pytest.approx(1.01)
