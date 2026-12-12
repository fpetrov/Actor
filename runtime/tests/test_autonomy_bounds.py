from dataclasses import replace
from graphlib import CycleError

import pytest

from actor_autonomy.bounds import Interval, ReplyBounds, UNKNOWN
from actor_autonomy.learning import Experience, RivalTurn


PLAY = RivalTurn("s", ("a", "b"), "a", 1, 0., "reply", ("x", "y"))
PASS = Experience("s", ("a", "b"), "b", 1, 0., status="terminated", outcome=0.)
WIN = Experience("reply", ("x", "y"), "x", 1, 0., status="terminated", outcome=1.)
LOSE = replace(WIN, outcome=-1.)


def test_only_an_observed_winning_reply_proves_loss_without_full_coverage():
    graph = ReplyBounds([PLAY, PASS, WIN])
    assert graph.observed == 3 and graph.states == 2
    assert graph.state("reply") == Interval(1., 1.)
    assert graph.state("s") == Interval(0., 0.)
    assert graph.actions("s", ("b", "a"))["a"] == (-1., -1.)
    assert graph.actions("reply", ("x", "y"))["y"] == UNKNOWN
    partial = ReplyBounds([PLAY, PASS, LOSE])
    assert partial.state("reply") == UNKNOWN
    assert partial.state("s") == (0., 1.)
    full = ReplyBounds([PLAY, PASS, LOSE, replace(LOSE, action="y"), LOSE])
    assert full.state("s") == (1., 1.) and full.observed == 4
    detached = full.actions("s", PLAY.legal)
    detached.clear()
    assert full.actions("s", PLAY.legal)["a"] == (1., 1.)


def test_time_limits_and_unseen_states_preserve_uncertainty():
    stop = replace(PASS, status="truncated", outcome=None)
    graph = ReplyBounds([stop])
    assert graph.observed == 0 and graph.state("s") == UNKNOWN
    assert graph.actions("t", ("z",)) == {"z": UNKNOWN}
    with pytest.raises(ValueError, match="mask"):
        graph.actions("s", ("a",))


@pytest.mark.parametrize("row", [
    replace(WIN, outcome=2.), replace(WIN, progress=.1), replace(WIN, ticks=2),
    LOSE, replace(WIN, legal=("x",)), Experience("u", ("a",), "a", 1, 0., "v", ("b",)),
    replace(WIN, key="s", legal=("a", "b"), action="a"),
])
def test_reject_conflicting_or_incompatible_transitions(row):
    with pytest.raises(ValueError):
        ReplyBounds([PLAY, WIN, row])


def test_cycle_and_state_budget():
    with pytest.raises(CycleError):
        ReplyBounds([PLAY, RivalTurn("reply", WIN.legal, "x", 1, 0., "s", PLAY.legal)])
    with pytest.raises(ValueError, match="state limit"):
        ReplyBounds([PLAY], limit=1)
