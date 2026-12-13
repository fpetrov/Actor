"""A request for reasons may refer only to the speaker's public record."""
import pytest

from actor_vigil import counsel, requests, social
from actor_vigil.dialogue import Statement, interpret, vocabulary
from test_vigil_social import NAMES, council_at, inquiry, said, scene, speak, update


def why(words="Лев, почему?", **kwargs):
    return inquiry(words, **kwargs)


def at_fire(person=1, intent="accuse", ref=3, age=6):
    return said(person, intent, ref, mode="council", age=age)


def hear(*rows, **opts):
    p = social.Perspective(clock=lambda: 30.)
    out = speak(p, council_at(20, *rows, **opts), 30.)
    assert out and p.initiative.log[-1]["topic"] == "basis"
    assert p.initiative.log[-1]["reply"] == len(rows)
    assert set(out) == {"voice", "text"} and out["voice"] == "council"
    assert not any(n in out["text"] for n in NAMES.values())
    return p, out["text"]


@pytest.mark.parametrize("line", [
    "Лев, почему?", "Лев а почему?", "Лев, почему ты так думаешь?",
    "ЛЕВ, с чего ты взял?", "Лев, с чего ты взяла?", "Лев, why?", "Лев why do you think so?",
])
def test_why_questions_identify_the_respondent_without_naming_a_suspect(line):
    lex = vocabulary(NAMES)
    note = Statement("ask_basis", 1)
    assert interpret(line, lex) == requests.listen(line, lex) == note
    assert not note.concern and not note.first_hand


@pytest.mark.parametrize("line", [
    "Почему?", "Лев, почему", "Лев, почему? Назови роль!", "Лев, почему голосуешь за Яна?",
    "Лев и Ян, почему?", "Лев, почему?!", "Лев а почему?",
])
def test_why_question_must_be_unambiguous_and_complete(line):
    lex = vocabulary({**NAMES, 5: "Лев А"})
    assert requests.listen(line, lex) == Statement("unknown")


@pytest.mark.parametrize("role", ["villager", "werewolf"])
@pytest.mark.parametrize("record,expected", [
    ([at_fire(intent="report")], "confirm"),
    ([at_fire(intent="mirror"), at_fire()], "confirm"),
    ([at_fire(4, "report"), at_fire()], "basis_public"),
    ([at_fire(4, "report", 2), at_fire()], "basis_guess"),
    ([at_fire(intent="report"), at_fire(intent="report", ref=4), at_fire()], "basis_guess"),
    ([at_fire(intent="report"), at_fire(intent="relay"), at_fire()], "basis_guess"),
    ([at_fire(3, "change", 1), at_fire(intent="deny", ref=0), at_fire()], "basis_dispute"),
    ([at_fire(), at_fire(4, "report")], "basis_guess"),
    ([at_fire()], "basis_guess"),
])
def test_explanation_uses_only_what_was_public_before_the_answer_being_challenged(record, expected, role):
    p, text = hear(*record, why(), role=role)
    proof = interpret(text, p.book.lexicon)
    assert proof == Statement(expected)
    assert not proof.first_hand and not proof.concern
    listener = social.Perspective(clock=lambda: 30.)
    update(listener, council_at(20, *record, why(), me=2))
    old = listener.book.estimates.copy(), listener.book.witnesses(3)
    update(listener, council_at(18, *record, why(), inquiry(text, person=1), me=2, seq=2))
    assert old == (listener.book.estimates, listener.book.witnesses(3))


@pytest.mark.parametrize("mode", ["aside", "whisper", "talk", "call", "sight_rune"])
def test_why_knows_neither_remote_histories_nor_the_private_basis_of_an_opinion(mode):
    side = (said(3, "", mode=mode) if mode == "sight_rune"
            else said(4, "report", 3, mode=mode, target=1))
    baseline, expected = hear(at_fire(), why())
    personal, actual = hear(side, at_fire(), why())
    assert baseline.book.estimates != personal.book.estimates
    assert expected == actual and interpret(actual, personal.book.lexicon) == Statement("basis_guess")


@pytest.mark.parametrize("rows", [
    [why()], [why(), at_fire()], [at_fire(2), why()], [at_fire(intent="relay"), why()],
    [at_fire(), at_fire(intent="nothing", ref=0), why()],
    [said(1, "report", 3, mode="aside", target=2), why()],
    [at_fire(), why(age=8.01)], [at_fire(), why(person=1)], [at_fire(), why(target=3)],
    [at_fire(), why(kind="aside")], [at_fire(), why("Ян, почему?")],
    [at_fire(), why(), at_fire(intent="report")],
    [dict(at_fire(), target=2), why()],
    [at_fire(intent="confirm", ref=0), at_fire(intent="report"), why()],
])
def test_why_without_a_current_public_referent_or_a_valid_question_has_no_reply(rows):
    p = social.Perspective(clock=lambda: 30.)
    v = council_at(19, *rows)
    update(p, v)
    assert not any(c.topic == "basis" for c in p.initiative.at_fire(v, 30.))


def test_question_cannot_reopen_yesterday_or_require_a_response_after_departure():
    p = social.Perspective(clock=lambda: 30.)
    update(p, council_at(19, at_fire()))
    v = council_at(19, why(), day=2, offset=1, seq=2)
    assert not speak(p, v, 30.)
    for ref in (1, 2, 3):
        p = social.Perspective(clock=lambda: 30.)
        v = council_at(19, at_fire(), why())
        del v.council.seats[ref - 1]
        update(p, v)
        assert not any(c.topic == "basis" for c in p.initiative.at_fire(v, 30.))
    p = social.Perspective(clock=lambda: 30.)
    assert not speak(p, scene(at_fire(), why(), phase="voting"), 30.)


def test_why_respects_silence_cooldown_late_defence_and_four_lines():
    p = social.Perspective(clock=lambda: 30., select=lambda f, c: "silence")
    assert not speak(p, council_at(19, at_fire(), why()), 30.)
    assert p.initiative.log[-1]["topic"] == "basis" and p.initiative.log[-1]["status"] == "withheld"
    p = social.Perspective(clock=lambda: 30.)
    assert not speak(p, council_at(20, at_fire(age=2), why()), 30.)
    p = social.Perspective(clock=lambda: 30.)
    answer = speak(p, council_at(5, at_fire(), why(), at_fire(3, "accuse", 1)), 30.)
    assert interpret(answer["text"], p.book.lexicon) == Statement("deny")
    for n in (3, 4):
        p = social.Perspective(clock=lambda: 30.)
        lines = [at_fire(1, intent, 0, 14 - 3*k) for k, intent in enumerate(("ask", "deny", "nothing")[:n-1])]
        out = speak(p, council_at(20, *lines, at_fire(age=3), why()), 30.)
        assert bool(out) == (n == 3)


def test_only_one_explanation_and_no_new_strategy_key():
    p = social.Perspective(clock=lambda: 30.)
    v = council_at(20, at_fire(), why())
    update(p, v)
    choice = next(c for c in p.initiative.at_fire(v, 30.) if c.topic == "basis")
    assert choice.labels == ("basis_guess", "silence")
    assert not counsel.key(False, choice) and not counsel.key(True, choice)
    out = speak(p, v, 30.)
    p.clock = lambda: 35.
    assert not speak(p, council_at(15, at_fire(), why(), inquiry(out["text"], person=1, age=5),
                                   why(person=4), seq=2), 35.)
