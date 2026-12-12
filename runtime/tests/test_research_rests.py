"""No inference of coincident events from separate marginal durations."""
from copy import deepcopy
from itertools import product

import pytest

from actor_research import rests, stats


def row(purpose, cause, wake, seconds, count=1):
    return dict(purpose=purpose, cause=cause, wake=wake, seconds=seconds, count=count)


def sample():
    return dict(seconds=12., waiting_s=10., waits={"watch": 6., "ceremony": 2.},
                pause_causes={"recipe": 2., "no_goal": 5., "retired": 3.}, rests=[
                    row("watch", "no_goal", "signal", 4., 2),
                    row("watch", "retired", "timer", 2.),
                    row("ceremony", "no_goal", "terminal", 1.),
                    row("ceremony", "retired", "boundary", 1.),
                ])


def test_recipe_waits_never_inflate_bounds_and_legacy_provides_no_events():
    p = sample()
    assert rests.field_bounds(p) == (3., 5.)
    assert rests.joint(p) == dict(rest_profiles=1, field_no_goal_s=4., rest_periods=5,
                                  wake_signal=2, wake_timer=1, wake_terminal=1, wake_boundary=1)
    del p["rests"]
    assert rests.field_bounds(p) == (3., 5.)
    with pytest.raises(ValueError, match="Missing joint"):
        rests.joint(p)
    empty = dict(seconds=1., waiting_s=.5, waits={}, pause_causes={"recipe": .5}, rests=[])
    assert rests.field_bounds(empty) == (0., 0.)
    assert rests.joint(empty)["rest_periods"] == 0


def test_all_integer_contingencies_between_zero_and_three_seconds_per_cell():
    for a, b, c, d in product(range(4), repeat=4):
        p = dict(seconds=16., waiting_s=a+b+c+d, waits={"no_kit": a+b, "recovery": c+d},
                 pause_causes={"no_goal": a+c, "backoff": b+d}, rests=[
                     row("no_kit", "no_goal", "timer", a), row("no_kit", "backoff", "timer", b),
                     row("recovery", "no_goal", "signal", c), row("recovery", "backoff", "error", d)])
        assert rests.field_bounds(p) == (max(0, a-d), a+min(b, c))
        assert rests.joint(p)["field_no_goal_s"] == a


def test_independently_rounded_components_still_sum():
    third = 1/3
    p = stats.rounded(dict(seconds=2., waiting_s=1., waits={"nightfall": 1.}, pause_causes={"no_goal": 1.},
                           rests=[row("nightfall", "no_goal", w, third) for w in ("timer", "signal", "cancelled")]))
    assert rests.joint(p)["field_no_goal_s"] == pytest.approx(.999999)
    p["rests"][0]["seconds"] = .32
    with pytest.raises(ValueError, match="disagree"):
        rests.joint(p)


@pytest.mark.parametrize("replacement", [
    {"purpose": "vote"}, {"cause": "recipe"}, {"cause": "other"}, {"wake": "noise"}, {"wake": []},
    {"count": True}, {"count": 0}, {"count": 1e5}, {"count": 10**9}, {"seconds": float("nan")},
    {"seconds": False}, {"seconds": -1}, {"private": "extra"}, {"purpose": "ceremony"},
    {"cause": "retired"},
])
def test_unknown_or_inconsistent_group_is_rejected(replacement):
    p = sample()
    p["rests"][0].update(replacement)
    with pytest.raises(ValueError):
        rests.joint(p)


@pytest.mark.parametrize("replacement", [
    {"waits": {"modified": 8.}}, {"waits": {"watch": 10.}}, {"waits": {"watch": True}},
    {"waits": None}, {"waiting_s": 9.}, {"seconds": 9.}, {"rests": {}}, {"rests": []},
    {"pause_causes": {"hunch": 10.}}, {"pause_causes": {"recipe": 2., "no_goal": 7.}},
])
def test_inconsistent_total_is_rejected(replacement):
    with pytest.raises(ValueError):
        rests.joint({**sample(), **replacement})


def test_duplicate_key_is_rejected_even_when_totals_match():
    p = sample()
    p["rests"][0].update(count=1, seconds=2.)
    p["rests"].append(deepcopy(p["rests"][0]))
    with pytest.raises(ValueError, match="duplicate"):
        rests.joint(p)
