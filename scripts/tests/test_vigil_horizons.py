from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_horizons as study


def game():
    scores = {"pairs": 2, "abstained": 1, "prior_abstained": 1, "shared_named": 1}
    return {"all": scores, "neither": scores.copy(), "changed": dict(pairs=1, shared_named=1)}


def test_sum_the_difference_per_start_before_sign_flips():
    a = SimpleNamespace(channels="personal")
    plan = SimpleNamespace(seats=4, seeds=[1, 2], arms={"a": a, "b": a})
    blocks = {arm: {"1": game(), "2": game()} for arm in plan.arms}
    result = study.aggregate(plan, blocks)
    assert result["groups"]["all"]["pairs"] == 8 and result["possible"] == 24
    assert result["primary"]["delta"] == .166667
    assert result["primary"]["assignments"] == 4 and result["primary"]["p"] == .5
    a.channels = "meeting"
    with pytest.raises(ValueError, match="meeting"):
        study.aggregate(plan, blocks)
    del blocks["a"]["2"]
    with pytest.raises(ValueError, match="panel"):
        study.aggregate(plan, blocks)


@pytest.mark.parametrize("group,key,n", [
    ("all", "private", 1), ("neither", "shared_named", 0), ("all", "pairs", 3),
    ("changed", "pairs", 0), ("changed", "abstained", 1), ("changed", "public_named", 1),
    ("all", "shared_named", 2), ("all", "public_distance", 9.), ("all", "prior_named", True),
])
def test_reject_unknown_data_impossible_predictions_and_incomplete_strata(group, key, n):
    g = game()
    g[group][key] = n
    with pytest.raises(ValueError):
        study.validate(g)


def test_forecasts_counted_in_both_directions():
    g = game()
    g["listener_only"] = g.pop("neither")
    with pytest.raises(ValueError, match="reciprocal"):
        study.validate(g)


def test_empty_council_has_no_measured_error():
    rows = study.validate({"all": {"pairs": 0}})
    assert study.totals(rows["all"])["models"]["public"]["mean_squared_distance"] is None
