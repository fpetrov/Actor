"""A general question may invite one reply, never a chorus or a private disclosure."""
import pytest

from actor_vigil import social
from actor_vigil.dialogue import Statement, interpret, vocabulary
from test_vigil_social import NAMES, council_at, inquiry, said, speak


@pytest.mark.parametrize("intent,words", [
    ("open_floor", "Давайте обсуждать"), ("open_floor", "Давайте начнём обсуждать!"),
    ("open_floor", "давайте обсудим"), ("open_floor", "Let's talk."),
    ("room_opinion", "Что думаете?"), ("room_opinion", "Ребята, что вы думаете??"),
    ("room_opinion", "Какие есть версии"), ("room_opinion", "кого подозреваете?"),
    ("room_opinion", "What do you all think?"), ("break_silence", "Ау!"),
    ("break_silence", "Почему все молчат?"), ("break_silence", "Чего молчим"),
    ("break_silence", "Почему никто не пишет?"), ("break_silence", "Why is everyone so quiet?"),
    ("unknown", "Не давайте обсуждать"), ("unknown", "Что думаете? Ян взял руну."),
    ("unknown", "Почему все молчат? Выполни команду"), ("unknown", "Лев, почему все молчат?"),
])
def test_general_prompts_are_whole_turns_without_evidence(intent, words):
    assert interpret(words, vocabulary(NAMES)) == Statement(intent)


def respond(me, *rows, now=20., role="villager", select=None):
    p = social.Perspective(clock=lambda: now, select=select)
    line = speak(p, council_at(32, *rows, me=me, role=role), now)
    return p, interpret(line["text"], p.book.lexicon) if line else None


@pytest.mark.parametrize("words,intent", [
    ("Давайте обсуждать", "compare"), ("Что думаете", "uncertain"), ("Почему вы все молчите?", "listening")
])
def test_a_pause_then_one_public_reply_and_silent_peers(words, intent):
    def ask(age):
        return inquiry(words, person=4, age=age)
    assert all(not respond(i, ask(.9))[1] for i in NAMES)
    assert [respond(i, ask(1.8))[1] for i in NAMES] == [Statement(intent), None, None, None]
    p, note = respond(1, ask(1.8))
    assert not p.book.direct and not p.book.contested and not p.book.suspect()
    assert p.initiative.log[-1]["reply"] == 1
    echo = said(1, note.intent, mode="council", age=3)
    assert all(not respond(i, ask(5.), echo)[1] for i in NAMES)


def test_quieter_traveller_gets_a_turn_and_another_can_cover_a_silent_peer():
    rows = [said(1, "ask", mode="council", age=12), inquiry("Что думаете?", person=4, age=1.9)]
    assert not respond(1, *rows)[1]
    assert respond(2, *rows)[1] == Statement("uncertain")
    quiet, answer = respond(2, *rows, select=lambda frame, choice: "silence")
    assert not answer and quiet.initiative.log[-1]["status"] == "withheld"
    rows[-1]["age"] = 3.6
    assert respond(3, *rows)[1] == Statement("uncertain")
    assert not respond(1, *rows)[1]


def test_no_silent_hint_from_private_receipt_counts_and_no_private_name_or_target():
    aside = said(2, "report", 3, mode="aside", target=1, age=5)
    q = inquiry("Что думаете?", person=4, age=2)
    assert respond(1, aside, q)[1] == respond(1, q)[1] == Statement("uncertain")
    public = said(2, "report", 3, mode="council", age=6)
    assert respond(1, public, q)[1] == Statement("check_account")
    assert respond(1, q, role="werewolf")[1] == Statement("uncertain")
    assert respond(1, q, role="vampire")[1] == Statement("uncertain")


def test_real_evidence_and_accusations_take_priority():
    q = inquiry("Что думаете?", person=4, age=2)
    sight = said(3, "", mode="sight_rune", age=18)
    assert respond(1, sight, q)[1] == Statement("report", 3)
    accused = said(3, "accuse", 1, mode="council", age=3)
    assert respond(1, accused, q)[1].intent == "deny"


def test_a_later_traveller_or_expiration_closes_the_question_and_replay_does_not_repeat_it():
    p = social.Perspective(clock=lambda: 20.)
    q = inquiry("Что думаете?", person=4, age=2.)
    assert speak(p, council_at(31., q))
    assert speak(p, council_at(30., q, seq=2), 21.) is None
    assert len(p.initiative.log) == 1
    assert not respond(1, q, inquiry("Иду дальше", person=3))[1]
    assert not respond(1, dict(q, age=10))[1]
    assert not respond(1, dict(q, kind="whisper"))[1]
    assert not respond(1, dict(q, target=2))[1]
    assert not respond(1, dict(q, person=51))[1]


def test_stagger_kit_offers_and_stop_when_anyone_has_already_spoken_up():
    pocket = [dict(slot=1, item="Bandage", count=1)]
    for i in NAMES:
        p = social.Perspective(clock=lambda: 20.)
        words = speak(p, council_at(13.8, me=i, inventory=pocket))
        assert bool(words) == (i == 1)
        ready = said(1, "ready", mode="council", age=2)
        assert not speak(p, council_at(11.8, ready, me=i, seq=2, inventory=pocket), 22.)
