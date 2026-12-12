from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_waiting as study


def seat(role="villager", purpose="watch", cause="no_goal", exact=False):
    p = dict(role=role, seconds=10., active_s=3., waiting_s=6., overhead_s=.75,
             pause_causes={cause: 5., "recipe": 1.}, waits={purpose: 5.})
    if exact:
        p.update(rests=[dict(purpose=purpose, cause=cause, wake="timer", count=2, seconds=5.)])
    return dict(summary=p, ref=371, speech=["not for publication"])


def fixture(exact=False):
    plan = SimpleNamespace(seats=3, arms=["a"], seeds=[7])
    players = [seat(exact=exact), seat(purpose="council", cause="backoff", exact=exact),
               seat("werewolf", "recovery", exact=exact)]
    data = study.collect(7, "a", players, {})
    metrics = dict(work_share=.3, retired_share=0., no_goal_share=.333333)
    counts = dict(people=3, seconds=30., active_s=9., wait_watch=5., wait_council=5.,
                  wait_recovery=5., pause_no_goal=10., pause_backoff=5., pause_recipe=3.)
    if exact:
        metrics["field_no_goal_share"] = .166667
        counts.update(rest_profiles=3, field_no_goal_s=5., rest_periods=6, wake_timer=6)
    return plan, {"a": {"7": data}}, {"a": {"7": metrics}}, {"a": {"counts": counts}}


@pytest.mark.parametrize("exact", [True, False])
def test_tighter_personal_bounds_cannot_be_widened_by_combining_seats(exact):
    args = fixture(exact)
    before = deepcopy(args)
    result = study.aggregate(*args)
    assert args == before
    civilians = result["sides"]["civilian"]
    # Aggregating marginals alone would produce [0, 5]. Here one person has
    # only field time and all of those seconds coincide with an empty agenda.
    assert civilians["counts"]["low_s"] == civilians["counts"]["high_s"] == 5.
    assert civilians["rates"]["low_share"] == .25
    assert result["all"]["rates"]["high_share"] == .166667
    assert ("field_no_goal_share" in civilians["rates"]) is exact
    assert result["sides"]["marked"]["counts"]["high_s"] == 0
    assert "publication" not in str(args) and "371" not in str(args)


@pytest.mark.parametrize("change", [
    {"field_no_goal_s": 1.}, {"rest_periods": 3}, {"wake_signal": 1},
    {"wake_signal": False}, {"low_s": 6.}, {"high_s": 1.}, {"high_s": float("inf")},
    {"wait_council": 8.}, {"ref": 1}, {"people": 1}, {"pause_no_goal": True},
    {"overhead_s": 20.},
])
def test_inconsistent_group_or_private_field_is_rejected(change):
    plan, blocks, cells, totals = fixture(True)
    blocks["a"]["7"]["civilian"].update(change)
    with pytest.raises(ValueError):
        study.aggregate(plan, blocks, cells, totals)


def test_operator_cannot_replace_duration_or_drop_a_seed():
    plan, blocks, cells, totals = fixture()
    totals["a"]["counts"]["wait_watch"] += 1
    with pytest.raises(ValueError, match="public time"):
        study.aggregate(plan, blocks, cells, totals)
    cells["a"]["7"]["work_share"] = .5
    with pytest.raises(ValueError, match="share"):
        study.aggregate(plan, blocks, cells, totals)
    del blocks["a"]["7"]
    with pytest.raises(ValueError, match="starting blocks"):
        study.aggregate(plan, blocks, cells, totals)


def test_join_is_never_inferred_from_partial_evidence():
    with pytest.raises(ValueError, match="Incomplete"):
        study.collect(0, "a", [seat(exact=True), seat("vampire")], {})
    with pytest.raises(ValueError, match="participant"):
        study.collect(0, "a", [seat("unknown")], {})
