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


def cooldown_view(mode="talk", *, gap=20, seq=1, channels=True, extra=(), ready=False):
    v = local(*greeting(mode, 1 if mode == "aside" else 0), *extra,
              gap=gap, seq=seq, voices=(), route_remaining=110 if seq == 1 else 0)
    # VigilNearby only adds addressable modes when OutsideReady.
    v.watch.earshot.cooldown = 0 if ready else 2.25
    v.nearby.people[0].ClearField("addressable")
    if not channels:
        v.watch.earshot.ClearField("channels")
    return v


@pytest.mark.parametrize("mode", ["talk", "whisper", "aside"])
def test_native_cooldown_hides_all_addressees_but_the_speaker_is_still_there(mode):
    p = participant_brain()
    first = cooldown_view(mode)
    f = update(p, first)
    assert p.review == 1 and f.facts["awaiting_reply"]
    assert social.Company()(f).wait_reason == "conversation"
    assert not p.initiative.voice(f, first, p.clock())
    p.clock = lambda: 23.
    rows = greeting(mode, 1 if mode == "aside" else 0, age=3.2)
    visible = local(*rows, gap=20, seq=2)
    assert update(p, visible).facts["awaiting_reply"]
    p.clock = lambda: 25.
    assert not update(p, visible).facts["awaiting_reply"]


@pytest.mark.parametrize("mode,options", [
    ("talk", dict(gap=99)), ("whisper", dict(gap=49)), ("aside", dict(gap=27)),
    ("talk", dict(channels=False)), ("talk", dict(ready=True))])
def test_cooldown_alone_cannot_extend_a_channel_or_its_range(mode, options):
    p = participant_brain()
    update(p, cooldown_view(mode, **options))
    assert not p.conversation.echo and not p.review


def test_fast_follow_up_bridges_a_cooldown_without_speaking_or_promising_early():
    p = participant_brain()
    rows = greeting(age=1.9)
    start = local(*rows, gap=23, voices=())
    start.nearby.people[0].ClearField("addressable")
    start.watch.earshot.cooldown = .6
    assert update(p, start).facts["awaiting_reply"]
    offer = ask(age=.02)
    quick = local(*rows, offer, gap=23, seq=2, voices=())
    quick.nearby.people[0].ClearField("addressable")
    quick.watch.earshot.cooldown = .47
    p.clock = lambda: 20.13
    f = update(p, quick)
    assert f.facts["awaiting_reply"] and not p.review
    assert not p.initiative.voice(f, quick, p.clock()) and not p.book.assignment
    p.clock = lambda: 20.7
    free = local(*rows, offer, gap=23, seq=3)
    f = update(p, free)
    assert social.Company()(f).wait_reason == "conversation"
    assert p.initiative.voice(f, free, p.clock())["target"] == 2
    assert not p.book.assignment
    p.clock = lambda: 21.3
    assert not update(p, free).facts["awaiting_reply"]


@pytest.mark.parametrize("follow", [ask("Разойдёмся"), ask("Купи бинт", target=3),
                                    ask("Купи бинт", mode="whisper"), ask("Нет")])
def test_an_unrelated_turn_ends_the_greeting_even_when_everyone_is_cooling_down(follow):
    p = participant_brain()
    update(p, cooldown_view())
    assert p.conversation.echo
    update(p, cooldown_view(extra=({**follow, "age": .01},), seq=2))
    assert not p.conversation.echo


def test_pending_greeting_is_a_bounded_wait_not_a_received_hello():
    p = participant_brain()
    v = local(ask("Привет!", age=.46))
    first = update(p, v)
    assert p.initiative.voice(first, v, p.clock())["target"] == 2
    p.clock = lambda: 20.23
    f = update(p, local(ask("Привет!", age=.69), seq=2))
    assert f.facts["awaiting_reply"] and not p.review and not p.conversation.echo
    p.clock = lambda: 21.6
    assert not update(p, local(ask("Привет!", age=2.06), seq=3)).facts["awaiting_reply"]
