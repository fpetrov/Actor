from dataclasses import asdict
from statistics import fmean
import random

import pytest

from actor_autonomy.trials import Trial, compare

OPTIONS = ("stay", "go", "signal")


def row(block, unit, rewards, group="front"):
    return Trial(f"trial.{block}", f"seat.{unit}", group, dict(zip(OPTIONS, rewards, strict=True)))


def test_equal_weight_per_start_and_stability_against_leaving_out_a_start():
    records = [row(1, i, (0, 1, .5)) for i in range(10)]
    records.extend((row(2, 1, (.4, .3, .5)), row(3, 1, (.4, .3, .5))))
    result = compare(records, OPTIONS, minimum=3, margin=.05)["front"]
    assert (result.units, result.blocks) == (12, 3)
    assert result.gains == pytest.approx((0., .8 / 3, .7 / 3))
    assert result.worst_omission == pytest.approx((0., -.1, .1))
    assert result.choice == result.select(OPTIONS) == "signal"
    assert result.select(("go", "signal", "stay")) is None
    assert result.select(("signal", "go")) is None
    assert result == compare(reversed(records), OPTIONS, minimum=3, margin=.05)["front"]
    assert compare(records, OPTIONS, minimum=4)["front"].choice == "stay"


def test_context_support_and_explicit_pooled_fit():
    records = [row(1, 1, (.2, .6, .6)), row(2, 1, (.2, .6, .6), "back")]
    local = compare(records, OPTIONS, minimum=2)
    assert set(local) == {"front", "back"}
    assert all(v.choice == "stay" and v.worst_omission is None for v in local.values())
    result = compare(records, OPTIONS, minimum=2, pooled=True)["pooled"]
    assert result.choice == "go"
    assert set(asdict(result)) == {"actions", "units", "blocks", "means", "gains", "worst_omission", "choice"}
    assert compare([], OPTIONS, minimum=2) == {}


def test_paired_omission_shortcut_agrees_with_rebuilding_the_sample():
    rng = random.Random(7764)
    for n in range(2, 40):
        ys = [[rng.random() for _ in OPTIONS] for _ in range(n)]
        records = [row(i, 0, v) for i, v in enumerate(ys)]
        result = compare(records, OPTIONS, minimum=3)["front"]
        expected = [min(fmean(v[k] - v[0] for i, v in enumerate(ys) if i != j)
                        for j in range(n)) for k in range(len(OPTIONS))]
        assert result.worst_omission == pytest.approx(expected)


@pytest.mark.parametrize("score", [True, None, "1", float("nan"), float("inf"), -1, 1.01])
def test_no_missing_or_invalid_scores(score):
    with pytest.raises(ValueError):
        row(1, 2, (score, 0, .5))
    with pytest.raises(ValueError):
        compare([], OPTIONS, minimum=3, margin=score)


def test_no_duplicate_units_partial_returns_or_uncertain_reference():
    scores = dict(stay=0, go=1, signal=1)
    record = Trial("a", "a", "a", scores)
    scores.clear()
    assert record.rewards["go"] == 1
    with pytest.raises(TypeError):
        record.rewards["go"] = 2
    with pytest.raises(ValueError):
        compare([record, record], OPTIONS, minimum=2)
    with pytest.raises(ValueError):
        compare([record], ("stay", "go"), minimum=2)
    with pytest.raises(ValueError):
        compare([], ("stay", "stay"), minimum=2)
    with pytest.raises(ValueError):
        compare([], OPTIONS, minimum=1)
    with pytest.raises(ValueError):
        compare([], OPTIONS, minimum=2, pooled=1)
