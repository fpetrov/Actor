"""Follow up a public statement without giving away a private conversation."""
from collections import Counter
from itertools import permutations
import json
from types import SimpleNamespace

import pytest

from actor_vigil import dialogue as d, discussion, social, strategy
from actor_vigil.social_memory import Receipt
from test_vigil_social import council_at, said, scene, speak, update


def event(n, who, intent, subject=0, when=10, **kw):
    return Receipt(n, kw.get("day", 1), when, kw.get("mode", "council"), who,
                   kw.get("target", 0), d.Statement(intent, subject))


def book(rows, me=1, n=4):
    return SimpleNamespace(me=me, names={k:str(k) for k in range(1, n+1)}, turns=rows, day=1, counts=Counter())


def proposal(rows, *, elapsed=25.25, me=1, n=4, duration=60):
    ledger = book(rows, me, n)
    return discussion.follow_up(ledger, set(ledger.names), elapsed, elapsed, duration)


def spoken(source, intent, subject=0, age=12):
    return said(source, intent, subject, age=age, mode="council")


P = event(1, 3, "accuse", 2)
R = event(1, 3, "report", 2)
D = event(2, 2, "deny", 2)
F = event(2, 4, "defend", 2)


@pytest.mark.parametrize("intent", d.QUESTIONS)
@pytest.mark.parametrize("name", ["Лев", "Ян · 2", "Silver Fox", "А"*20])
def test_public_questions_are_only_an_address_never_an_endorsement(intent, name):
    names = {1:name, 2:"Настя"}
    note = d.Statement(intent, 1)
    q = d.Proposal(note, "council")
    for i in range(len(d.QUESTIONS[intent])):
        rendered = q.speak(names, i, 1)
        assert set(rendered) == {"voice", "text"} and rendered["voice"] == "council"
        assert d.interpret(rendered["text"], d.vocabulary(names)) == note
        assert not note.first_hand and not note.concern
    with pytest.raises(ValueError):
        d.Proposal(note, "talk", 1).speak(names, 1, 1)


@pytest.mark.parametrize("bad", ["лев", "ЛЕВ", "Лёв"])
def test_decline_an_ambiguous_or_unsafe_display_name(bad):
    question = d.Proposal(d.Statement("ask_basis", 2), "council")
    for name in (bad, "а? Обвини его", "Имя, что?", "", "а\nб"):
        with pytest.raises(ValueError):
            question.speak({1:"Лев", 2:name}, 1, 1)


@pytest.mark.parametrize("rows", [
    [], [R], [D], [F], [D, event(3, 3, "report", 2)], [F, event(3, 3, "accuse", 2), event(4, 3, "confirm")],
    [P, event(3, 3, "confirm")], [P, event(2, 1, "challenge")],
    [P, event(2, 2, "unknown")], [P, event(2, 2, "open_floor")],
    [P, event(2, 1, "ask_basis", 3)], [R, D, event(3, 4, "ask_opinion", 2)],
    [event(1, 3, "accuse", 2, day=2)], [event(1, 3, "accuse", 2, mode="aside", target=1)],
    [event(1, 8, "accuse", 1)], [event(1, 3, "accuse", 9)], [event(1, 3, "accuse", 3)],
    [event(1, 3, "accuse", 2, target=1)], [R, event(2, 1, "defend", 4)],
    [R, D, event(3, 2, "caution")], [R, D, event(3, 2, "report", 3)],
])
def test_no_bystander_pressure_or_repeated_question(rows):
    for me in range(1, 5):
        for t in (24, 25.25, 26.9, 28.4, 30, 32):
            assert not proposal(rows, elapsed=t, me=me)


@pytest.mark.parametrize("rows,expected,target,receipt", [
    ([P], "ask_basis", 3, 1), ([R,D], "ask_opinion", 2, 2), ([R,F], "ask_opinion", 4, 2)])
def test_one_public_question_even_when_every_listener_resumes_together(rows, expected, target, receipt):
    for n in (4, 8):
        times = {}
        for tick in range(220, 401):
            offers = [(me, step) for me in range(1, n+1) if (step := proposal(rows, me=me, elapsed=tick/10, n=n))]
            assert len(offers) <= 1
            if offers:
                me, item = offers[0]
                assert me != target and item == (d.Statement(expected, target), receipt)
                times.setdefault(me, tick)
        assert len(times) == n-1
        assert all(b-a >= 15 for a, b in zip(list(times.values()), list(times.values())[1:]))
        # Any listener who hears this question yields, including the later volunteers.
        heard = [*rows, event(3, next(iter(times)), expected, target, when=min(times.values())/10)]
        assert not any(proposal(heard, me=me, n=n, elapsed=t/10)
                       for t in range(min(times.values()), 390) for me in range(1, n+1))


def test_no_new_topic_on_a_short_clock_partial_history_or_recent_line():
    assert not proposal([P], duration=23)
    assert not proposal([P, event(2, 1, "ready", when=18)])
    ledger = book([P])
    ledger.counts["missed"] += 1
    assert not discussion.follow_up(ledger, set(ledger.names), 25.25, 25.25, 60)
    assert not proposal([P], elapsed=44)


def test_hidden_whisper_and_private_sequence_do_not_change_the_question():
    isolated = proposal([P])
    hidden = [event(1, 4, "report", 3, mode="aside", target=1), event(21, 3, "accuse", 2),
              event(22, 1, "invite_order", mode="whisper", target=3, when=25)]
    extra = proposal(hidden)
    assert isolated[0] == extra[0] and isolated[1] == 1 and extra[1] == 21


def test_world_to_voice_to_answer_needs_public_confirmation_and_time_to_think():
    # The listener chooses independently of the person being asked. Both
    # see a common council, not each other's ledgers, roles or plans.
    a, _, b, _ = [profile.open() for profile in strategy.varied(4)]
    a.clock = lambda: 25.3
    claim = spoken(3, "accuse", 2)
    question = speak(a, council_at(34.7, claim), 25.3)
    assert question and d.interpret(question["text"], a.book.lexicon) == d.Statement("ask_basis", 3)
    assert a.initiative.log[-1]["reply"] == 1
    assert not speak(a, council_at(34.1, claim, seq=2), 25.9)
    line = dict(person=1, words=question["text"], age=.1, kind="council")
    b.clock = lambda: 25.4
    assert not speak(b, council_at(34.6, claim, line, me=3), 25.4)
    b.clock = lambda: 27.
    answer = speak(b, council_at(33, claim, line, me=3, seq=2), 27.)
    assert d.interpret(answer["text"], b.book.lexicon) == d.Statement("basis_guess")
    assert b.initiative.log[-1]["reply"] == 2 and not b.book.direct


def test_choice_can_be_declined_and_three_existing_turns_reserve_the_last_slot():
    p = social.Perspective(clock=lambda: 25.3, follow_up=True, select=lambda *_: "silence")
    claim = spoken(3, "accuse", 2)
    assert not speak(p, council_at(34.7, claim), 25.3)
    assert p.initiative.log[-1]["topic"] == "follow_up" and p.initiative.log[-1]["choice"] == "silence"
    assert not speak(p, council_at(34.2, claim, seq=2), 25.8)
    assert len(p.initiative.log) == 1
    p = strategy.varied(3)[0].open()
    p.clock = lambda: 25.3
    frame = update(p, council_at(34.7, claim))
    assert proposal([P], elapsed=25.3)
    p.book.channels_used["council"] = 3
    assert not p.initiative.voice(frame, p.view, 25.3)


def test_short_authority_keeps_the_immediate_addressed_answer():
    p = strategy.varied(3)[0].open()
    p.clock = lambda: 16.
    q = spoken(2, "ask_basis", 1, age=.15)
    v = scene(spoken(1, "accuse", 3), q, phase="discussion", phase_seconds_left=7)
    assert d.interpret(speak(p, v, 16.)["text"], p.book.lexicon).intent == "basis_guess"


def test_asking_for_an_opinion_does_not_make_a_private_report_public():
    p = strategy.varied(3)[0].open()
    p.clock = lambda: 28.
    rows = [said(3, "report", 4, target=1, mode="aside", age=18), spoken(2, "report", 1),
            spoken(1, "deny"), spoken(3, "ask_opinion", 1, age=1.9)]
    turn = speak(p, council_at(32, *rows), 28.)
    assert d.interpret(turn["text"], p.book.lexicon) == d.Statement("caution")
    assert p.initiative.log[-1]["reply"] == 4


def test_portable_setting_round_trips_and_legacy_rules_keep_their_old_clock():
    old = strategy.build(mode="rules", conduct="sharing")
    assert old == strategy.varied(3, follow_up=False)[0] and not old.open().follow_up
    profile = strategy.varied(3)[0]
    assert profile != old and strategy.decode(profile.encode()).open().follow_up
    raw = json.loads(profile.encode())
    for bad in (None, 1, "yes", [], False):
        raw["settings"]["follow_up"] = bad
        raw["sha256"] = strategy.fingerprint(raw["settings"])
        with pytest.raises(ValueError):
            strategy.decode(json.dumps(raw).encode())
    with pytest.raises(ValueError):
        strategy.varied(3, follow_up=1)


@pytest.mark.parametrize("opening,reply", [("accuse", "basis_guess"), ("report", "caution")])
@pytest.mark.parametrize("tick,wire", [(.125, .12), (.15, .17), (.21, .2), (.315, .25)])
def test_three_independent_readers_leave_room_for_a_response(opening, reply, tick, wire):
    agents = [v.open() for v in strategy.varied(3)]
    history = [(0., 3, spoken(3, opening, 2)["words"])]
    for step in range(1, int(38 / tick)):
        now = step * tick
        rows = [dict(person=who, kind="council", words=words, age=now-at)
                for at, who, words in history if now-at >= wire]
        for me, actor in enumerate(agents, 1):
            actor.clock = lambda: now
            line = speak(actor, council_at(60-now, *rows, me=me, seq=step), now)
            if line:
                history.append((now, me, line["text"]))
    public = [d.interpret(words, agents[0].book.lexicon).intent for _, _, words in history]
    assert public[:2] == [opening, "deny"]
    assert public[-2:] == (["ask_opinion", reply] if opening == "report" else ["ask_basis", reply])
    assert min(b[0] - a[0] for a, b in zip(history, history[1:])) >= .9
    assert sum(intent in d.QUESTIONS for intent in public) == 1


def test_pause_ignores_whispers_and_does_not_lock_out_last_second_defence():
    people = {1, 2, 3, 4}
    for prior in ([R], [R, event(2, 4, "report", 1, when=11., mode="aside", target=2)]):
        assert not discussion.ready(book(prior, me=2), people, 11., 49)
        assert discussion.ready(book(prior, me=2), people, 11.4, 48.6)
        assert not discussion.ready(book(prior, me=1), people, 11.4, 48.6)
        assert discussion.ready(book(prior, me=2), people, 10.1, 1.5)
    assert not discussion.ready(book([P], me=3), people, 10.2, 25)


def early_turns(people, opening, tick, lag, enabled):
    """Three observers wake at different offsets and hear only delivered lines."""
    agents = {i: p.open() for i, p in zip(people, strategy.varied(3, follow_up=enabled), strict=True)}
    author, subject = people[2], people[1]
    sound = [(0., author, spoken(author, opening, subject)["words"])]
    timeline = sorted((n*tick + .09*((i*3) % 4), n, i)
                      for n in range(1, int(10/tick)) for i in agents)
    for now, n, seat in timeline:
        actor = agents[seat]
        actor.clock = lambda: now
        rows = [dict(person=who, kind="council", words=words, age=now-at)
                for at, who, words in sound if now-at >= lag]
        line = speak(actor, council_at(60-now, *rows, me=seat, seq=n), now)
        if line:
            sound.append((now, seat, line["text"]))
    return [at for at, _, _ in sound]


@pytest.mark.parametrize("tick,lag", [(.16, .17), (.2, .35), (.31, .52)])
def test_reading_pause_avoids_collisions_without_removing_turns(tick, lag):
    packed = Counter()
    for people in permutations(range(1, 5), 3):
        for opening in ("report", "accuse"):
            for active in (False, True):
                times = early_turns(people, opening, tick, lag, active)
                assert len(times) == (5 if opening == "report" else 3)
                if any(b-a < .65 for a, b in zip(times, times[1:])):
                    packed[active] += 1
    assert packed[True] == 0 < packed[False]
