"""No estimator is allowed to manufacture a label or bypass today's action mask."""
from dataclasses import asdict, replace
import json
import random

import pytest

from actor_autonomy.learning import Credit, Demonstration, Experience, Imitation, RivalTurn, Values


def terminal(reward=1., **fields):
    return replace(Experience("s", ("a", "b"), "a", 1, 0., status="terminated", outcome=reward), **fields)


def checked(data):
    return json.loads(json.dumps(data, allow_nan=False))


def test_imitation_is_legal_separate_and_abstains():
    m = Imitation()
    for action in "aba":
        m.teach(Demonstration("x", ("a", "b"), action, "teacher"))
    restored = Imitation.restore(checked(m.export()))
    assert restored.choose("x", ("b", "a")) == "a"
    assert restored.choose("x", ("b", "c")) == "b"
    assert restored.choose("z", ("b", "c")) is None and restored.sources == {"teacher": 3}
    with pytest.raises(ValueError):
        Demonstration("x", ("b",), "a", "judge")
    with pytest.raises(TypeError):
        Values().update(Demonstration("x", ("a",), "a", "judge"))
    with pytest.raises(ValueError):
        Imitation.restore({**m.export(), "sources": {}})


def test_end_of_interval_credit_and_time_cost():
    c = Credit(gamma=.5, tick_cost=1., outcome_weight=2.)
    assert c.target(terminal(ticks=3), 999) == pytest.approx(.25 * 2 - 1.75)
    assert c.target(Experience("s", ("a",), "a", 2, 2., "t", ("b",)), 4.) == pytest.approx(.5)
    assert Credit(gamma=1., tick_cost=2.).target(terminal(ticks=3)) == -5.


@pytest.mark.parametrize("changes", [
    {"ticks": False}, {"ticks": 0}, {"key": ""}, {"action": "x"}, {"status": "truncated"},
    {"legal": ("a", "a")}, {"outcome": None}, {"outcome": float("nan")}, {"progress": True},
    {"next_key": "oops"}, {"next_legal": ("b",)}, {"status": "terminated", "outcome": float("inf")},
])
def test_check_samples(changes):
    with pytest.raises(ValueError):
        terminal(**changes)


def test_public_alternating_returns_use_the_rivals_best_reply_only_when_declared():
    turn = RivalTurn("opening", ("a",), "a", 1, .1, "s", ("a", "b"))
    own = Experience("again", ("a",), "a", 1, .1, "s", ("a", "b"))
    answers = [terminal(-1.), terminal(1., action="b")]
    for online in (False, True):
        table = Values(Credit(.5, 0.))
        batch = [*answers, turn, own]
        if online:
            for row in batch:
                table.update(row)
        else:
            table.fit(batch, passes=2)
        assert table.scores("opening", ("a",)) == {"a": -.4}
        assert table.scores("again", ("a",)) == {"a": .6}
    assert RivalTurn(**asdict(turn)) == turn
    with pytest.raises(TypeError):
        Experience(**asdict(turn))
    with pytest.raises(ValueError):
        replace(turn, next_key="", next_legal=(), status="terminated", outcome=1.)


def test_synchronous_replay_support_truncation_and_online_update():
    d = Experience("start", ("m",), "m", 2, 0., "s", ("a", "b"))
    stop = replace(terminal(), outcome=None, status="truncated", progress=500.)
    data = [d, d, terminal(3.), terminal(1.), terminal(10., action="b"), stop]
    m = Values(Credit(.5, 0.), min_support=2).fit(data, passes=1)
    assert m.scores("start", ("m",)) == {"m": 0}
    m.fit(data, passes=2)
    assert m.scores("start", ("m",)) == {"m": .5}
    assert m.scores("s", ("a", "b")) == {"a": 2.}
    assert m.skipped == 1 and m.updates == 10 and m.choose("s", ("b",)) is None
    m.update(stop)
    assert m.skipped == 2 and m.updates == 10
    m.update(terminal(10., action="b"))
    assert m.choose("s", ("a", "b")) == "b"
    n = Values.restore(checked(m.export()))
    n.update(d)
    m.update(d)
    assert n.export() == m.export()
    assert n.choose("other", ("c",), epsilon=1, rng=random.Random(5)) == "c"
    with pytest.raises(ValueError):
        n.choose("other", ("c",), epsilon=.4)
    with pytest.raises(ValueError):
        m.credit.target(stop)


@pytest.mark.parametrize("field,value", [
    ("rows", [["s", "m", 2, 0]] * 2), ("min_support", False), ("updates", 0),
    ("credit", {}), ("rows", [["s", "a", 1, float("nan")]]), ("rows", [["s", "a", 0, 1]]),
])
def test_invalid_checkpoint(field, value):
    m = Values().fit([terminal()])
    with pytest.raises(ValueError):
        Values.restore({**m.export(), field: value})
