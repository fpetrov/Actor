"""Public form is not a side channel for a private conversation."""
import pytest

from actor_vigil import dialogue as d, requests, social
from test_vigil_social import NAMES, said, scene, speak


@pytest.mark.parametrize("intent", d.SPOKEN)
def test_both_listeners_recover_every_form_person_and_landmark(intent):
    names = {i: "А" * 19 + str(i) for i in range(1, 9)}
    words = d.vocabulary(names)
    forms = d.SPOKEN[intent]
    assert forms[:len(d.SAYINGS[intent])] == d.SAYINGS[intent]
    assert len(forms) == len(set(map(d.normalize, forms)))
    for i, form in enumerate(forms):
        for place in ("", *d.LANDMARKS) if "{place}" in form else ("",):
            for person in names if "{who}" in form else (0,):
                note = d.Statement(intent, person, place)
                if intent == "last_stop" and not place:
                    with pytest.raises(ValueError, match="landmark"):
                        d.Proposal(note, "talk", 2).speak(names, (i - 1) % len(forms), 1)
                    assert d.interpret(form.format(place="рядом"), words).intent == "unknown"
                    continue
                line = d.Proposal(note, "talk", 2).speak(names, (i - 1) % len(forms), 1)
                assert line == dict(text=form.format(who=names.get(person), place=d.LANDMARKS.get(place, "рядом")),
                                    voice="talk", target=2)
                assert d.interpret(line["text"], words) == requests.listen(line["text"], words) == note


def test_council_cannot_encode_an_earlier_aside_or_the_number_of_distress_calls():
    saw = said(4, "", mode="sight_rune", age=12.)
    whisper = said(1, "report", 4, mode="aside", target=2, age=8.)
    def council(*prior):
        p = social.Perspective(clock=lambda: 20.)
        line = speak(p, scene(saw, *prior, phase="discussion", phase_seconds_left=15.))
        assert d.interpret(line["text"], p.book.lexicon) == d.Statement("report", 4)
        return line
    assert council() == council(whisper) == council(whisper, said(1, "alarm", mode="call", age=5.))
    assert d.Proposal(d.Statement("accuse", 4), "council").speak(NAMES, 3, 2) == {
        "voice": "council", "text": "Под подозрением — Ян"}


def test_declining_to_name_someone_is_not_a_promise_about_the_secret_ballot():
    proposal = d.Proposal(d.Statement("caution"), "council")
    variants = {proposal.speak(NAMES, seat, 1)["text"] for seat in NAMES}
    assert len(variants) == 4
    assert not any(stem in line.casefold() for line in variants
                   for stem in ("голос", "воздерж", "пропущ", "камень"))
    words = d.vocabulary(NAMES)
    for old in ("Мне не хватает улик. Я пока воздержусь.", "По одному слуху я голосовать не буду.",
                "Не хватает улик. Пропущу голосование.", "Мне пока не за кого голосовать."):
        assert old not in variants
        assert d.interpret(old, words) == requests.listen(old, words) == proposal.statement


def test_distress_calls_vary_on_a_second_injury_without_implying_a_previous_one():
    plan = d.Proposal(d.Statement("alarm", place="mill"), "call")
    lines = [plan.speak(NAMES, seat, 1, count)["text"] for seat in range(4) for count in range(2)]
    assert len(set(lines)) == 8
    assert all("снова" not in line and "у мельницы" in line for line in lines)


@pytest.mark.parametrize("names", ({}, {2: "Ян", 3: "ЯН"}, {2: "Алёна", 3: "Алена"},
                                    {2: "<Ян>"}, {2: "Я" * 72}))
def test_unclear_testimony_fails_without_truncation_or_substitution(names):
    with pytest.raises(ValueError):
        d.Proposal(d.Statement("report", 2), "council").speak(names, 1, 1)
