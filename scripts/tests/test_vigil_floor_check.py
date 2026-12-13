"""A quiet gap only counts when the correct speaker responds to the public question."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_floor_check as f
import vigil_home_results as public
import vigil_practice as practice


def turn(at_s, actor, intent, about=0):
    return dict(at_s=at_s, actor=actor, intent=intent, about=about)


A = turn(.3, 3, "accuse", 2)
R = turn(.3, 3, "report", 2)
D = turn(2, 2, "deny")
Q = turn(25, 1, "ask_basis", 3)
O = turn(27, 3, "ask_opinion", 2)
G = turn(26.48, 3, "basis_guess")
C = turn(28.54, 2, "caution")


@pytest.mark.parametrize("topic,turns,reply", [("basis", [A, D, Q, G], "basis_guess"),
                                              ("opinion", [R, D, O, C], "caution")])
def test_controls_and_travellers_are_separate(topic, turns, reply):
    base = dict(topic=topic, seed=2632, listeners=4)
    data = practice.assess(topic + "-after", dict(base, active=True, rows=turns))
    assert data["reply"] == reply and data["questions"] == 1 and data["quiet_s"] >= 20
    ctrl = practice.assess(topic + "-before", dict(base, active=False, rows=turns[:2]))
    pair = {topic + "-before": ctrl, topic + "-after": data}
    cases = {name: list(practice.CASES[name]) for name in pair}
    public.verify(pair, cases)
    for changed in (dict(shortest_s=.64), dict(delay_s=9), dict(reply="heard"), dict(turns=1)):
        with pytest.raises(ValueError, match="public home"):
            public.verify({**pair, topic + "-after": dict(data, **changed)}, cases)
    assert ctrl == {"turns": 2, "questions": 0, "speakers": 2, "shortest_s": 1.7}
    for change in (dict(topic="other"), dict(seed=2602), dict(listeners=3), dict(active=False),
                   dict(active=1), dict(rows=turns[:2])):
        with pytest.raises(ValueError):
            practice.assess(topic + "-after", {**base, "active": True, "rows": turns, **change})


@pytest.mark.parametrize("edits", [dict(at_s=True), dict(at_s=26.2), dict(at_s=17), dict(at_s=float("nan")),
                                   dict(actor=3), dict(actor=4), dict(about=2), dict(intent="ask_opinion"),
                                   dict(intent="unknown"), dict(words="private")])
def test_reject_unrelated_question_or_extra_data(edits):
    with pytest.raises(ValueError):
        f.summarize("basis", True, [A, D, {**Q, **edits}, G])


@pytest.mark.parametrize("topic,rows", [
    ("basis", [A, Q]), ("basis", [A, Q, G, G]), ("basis", [A, Q, Q, G]),
    ("basis", [A, D, turn(2.05, 3, "ask"), Q, G]),
    ("basis", [A, Q, turn(26, 1, "basis_guess")]), ("basis", [A, Q, turn(34, 3, "basis_guess")]),
    ("basis", [A, turn(22, 2, "deny"), Q, G]), ("basis", [A, Q, turn(26, 3, "basis_public")]),
    ("basis", [A, O, C]), ("opinion", [R, O, C]), ("opinion", [A, D, O, C]),
    ("opinion", [R, D, O, turn(28, 2, "accuse", 1)])])
def test_unsupported_or_missing_answer_is_not_a_conversation(topic, rows):
    with pytest.raises(ValueError):
        f.summarize(topic, True, rows)
