from dataclasses import replace
import random

import pytest

from actor_autonomy.explore import Frontier
from actor_autonomy.learning import Experience, RivalTurn


START = RivalTurn("s", ("a", "b"), "a", 1, 0., "middle", ("x", "y"))
END = Experience("middle", ("x", "y"), "x", 1, 0., status="terminated", outcome=1.)
CLOSE = replace(END, key="s", legal=START.legal, action="b")


def test_prioritize_short_observed_routes_and_finish_with_an_untried_move():
    archive = Frontier()
    rng = random.Random(2)
    assert not archive.complete and not archive.plan(rng)
    assert archive.record([START, END]) == 2
    assert archive.record([START, END]) == 0
    assert archive.states == 2 and archive.observed == 2
    target, = archive.plan(rng)
    assert target.check("s", ("b", "a")) == "b"
    archive.record([CLOSE])
    path = archive.plan(rng)
    assert [(s.key, s.action) for s in path] == [("s", "a"), ("middle", "y")]
    assert archive.untried("middle", ("x", "y")) == ("y",)
    with pytest.raises(ValueError):
        path[1].check("wrong", ("x", "y"))
    with pytest.raises(ValueError):
        path[1].check("middle", ("x",))
    assert archive.record([START, replace(END, action="y")]) == 1
    assert archive.complete and not archive.plan(rng)


@pytest.mark.parametrize("example", [
    [], [START], [END], [START, START], [START, replace(END, key="wrong")],
    [START, replace(END, legal=("x",))], [START, replace(END, outcome=-1.)],
    [START, replace(END, progress=1.)], [replace(CLOSE, action="a")],
    [replace(CLOSE, status="truncated", outcome=None)],
])
def test_rejected_episodes_never_partly_update_the_frontier(example):
    archive = Frontier()
    archive.record([START, END])
    with pytest.raises(ValueError):
        archive.record(example)
    assert archive.observed == 2 and archive.untried("s", START.legal) == ("b",)


def test_abort_on_depth_and_capacity_limits():
    for archive in (Frontier(limit=1), Frontier(depth=1)):
        with pytest.raises(ValueError):
            archive.record([START, END])
        assert archive.observed == archive.states == 0 and not archive.complete
