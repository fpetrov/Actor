"""Scripted conversations exercise each independent listener in turn."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_group_turns as turns


@pytest.mark.parametrize("players", [4, 8])
@pytest.mark.parametrize("case", turns.CASES)
def test_a_complete_street_or_council_exchange(players, case):
    timings = dict(first=[], warm=[])
    result = turns.exercise(players, case, timings)
    expected = turns.CASES[case][1]
    assert result["responses"] == ({expected: 1} if expected else {})
    assert result["matched"] == int(bool(expected))
    assert result["other_direct"] == {}
    assert result["other_heard"] == ({"ask": 1, "nothing": 1} if case == "idle" else {})
    assert len(timings["first"]) == players - 1 and len(timings["warm"]) == (players - 1) * 35
    if expected:
        assert 0 < result["first_s"] < 6
    else:
        assert result["first_s"] is None


@pytest.mark.parametrize("players", [4, 8])
@pytest.mark.parametrize("start,reply,follow,expected", [
    ("Привет!", "hello", "Пойдём вместе?", "along"), ("Привет!", "hello", "Как дела?", "about_watch"),
    ("Привет!", "hello", "Купите бинт", "accept_kit"), ("Привет!", "hello", "", ""),
    ("Давайте ходить вместе", "along", "Пойдём вместе к мельнице?", "accept_meet"),
    ("Народ, кто со мной?", "along", "Встретимся у лавки?", "accept_meet"),
])
def test_the_same_traveller_can_take_a_second_turn_after_a_typing_pause(players, start, reply, follow, expected):
    from actor_vigil import social
    agents = [p.open() for p in turns.strategy.varied(players - 1)]
    names = {i: turns.NAMES[i-1] for i in range(1, players+1)}
    history = [(0, dict(person=players, words=start, target=0, kind="talk"))]
    speaker = first = 0
    answers = []
    for step in range(52):
        if follow and first and step == first + 15:
            history.append((step, dict(person=players, words=follow, target=0, kind="talk")))
        pending = []
        for me, p in enumerate(agents, 1):
            v = turns.scene(players, "greeting", me, step, history, names)
            p.clock = lambda: 20. + step/5
            frame = p.observe(turns.jobs.from_view(v, str(me), "test"), v)
            if reply == "hello" and me == speaker and first < step < first + 15:
                assert social.Company()(frame).wait_reason == "conversation"
            if me == speaker and step >= first + 26:
                assert not frame.facts.get("awaiting_reply")
            words = p.initiative.voice(frame, v, p.clock())
            if words:
                assert words["voice"] == "talk" and words["target"] == players
                intent = turns.dialogue.interpret(words["text"], p.book.lexicon).intent
                answers.append((me, intent))
                if not speaker:
                    first, speaker = step, me
                pending.append((step, dict(person=me, words=words["text"], target=players, kind="talk")))
        history.extend(pending)
    assert speaker
    assert answers == [(speaker, reply)] + ([(speaker, expected)] if follow else [])
