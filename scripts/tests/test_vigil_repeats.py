"""Two matched controls give one range per initial state."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_repeats as checks

WIN, VOTES = checks.WIN, checks.VOTES


def example():
    def points(values):
        return dict(points=values)

    return dict(config="a"*64, assembly="b"*64, reference="choice",
                seeds=[928, 929, 930, 931], seats=4, arms=["repeat", "choice", "other"], metrics={
        WIN: dict(choice=points([0, 1, 0, 1]), repeat=points([0, 1, 1, 0]), other=points([1, 0, 1, 1])),
        VOTES: dict(choice=points([0, .666667, 1, 1]), repeat=points([.666667, .666667, 1, .333333]),
                    other=points([.333333, 1, 0, 1]))})


def test_controls_have_equal_wins_even_when_two_winners_change():
    panel = example()
    result = checks.describe(panel)
    assert result["counts"] == dict(starts=4, reference_wins=2, repeat_wins=2,
                                    correct_votes_changes=2, winner_changes=2,
                                    both_changed=1, same_winner_different_votes=1)
    assert result["against_both"] == {metric: dict(other=dict(above=1, below=1, within=2))
                                      for metric in (WIN, VOTES)}
    swapped = deepcopy(panel)
    for metric in (WIN, VOTES):
        d = swapped["metrics"][metric]
        d["repeat"], d["choice"] = d["choice"], d["repeat"]
    assert checks.describe(swapped) == result


def test_mixed_start_is_removed_as_one_complete_pair_in_sensitivity_only():
    output = checks.combine(dict(coordination=example(), single=dict(arms=["single"])))
    assert set(output["panels"]) == {"coordination"}
    assert output["counts"]["starts"] == 4
    assert output["without_931"] == dict(starts=3, reference_wins=1, repeat_wins=2,
                                         correct_votes_changes=1, winner_changes=1,
                                         both_changed=0, same_winner_different_votes=1)
    with pytest.raises(ValueError):
        checks.combine(dict(old=example(), new=example()))
    with pytest.raises(ValueError):
        checks.combine(dict(only=dict(arms=["one"])))


@pytest.mark.parametrize("metric,value", [
    (WIN, False), (WIN, .5), (WIN, 2), (WIN, 1e-6), (VOTES, .333331),
    (VOTES, -.333333), (VOTES, 1.333333), (VOTES, float("nan")),
])
def test_refuse_fractional_actors_and_unrounded_counts(metric, value):
    panel = example()
    panel["metrics"][metric]["other"]["points"][0] = value
    with pytest.raises(ValueError):
        checks.describe(panel)


def test_do_not_fill_unknown_or_incomplete_controls():
    panel = example()
    panel["metrics"][WIN]["repeat"]["points"].pop()
    with pytest.raises(ValueError):
        checks.describe(panel)
    unknown = example()
    unknown["metrics"][VOTES]["extra"] = {"points": [0] * 4}
    with pytest.raises(ValueError):
        checks.describe(unknown)
    for change in (dict(seeds=[1, 2, 2, 3]), dict(reference="repeat"), dict(seats=5)):
        with pytest.raises(ValueError):
            checks.describe(dict(example(), **change))


def test_matching_labels_alone_cannot_turn_another_arm_into_a_repeat():
    plan = checks.scores.Panel.model_validate(dict(study="vigil.panel.v1", order_seed=0, seats=4, seconds=285,
        seeds=[2, 3], reference="control", arms={"control": {"channels": "meeting"},
                                                "repeat": {"channels": "both"}}))
    cells = dict(starts={"2": "a"*64, "3": "b"*64}, values={a: {"2": {}, "3": {}} for a in plan.arms},
                 manifest_sha256={f"{s}-{a}": str(i)*64 for i, (s, a) in enumerate(plan.order())})
    stats = dict(totals={a: dict(counts=dict(games=2)) for a in plan.arms}, paired=dict(repeat={}))
    with pytest.raises(ValueError, match="identical repeat"):
        checks.scores.check_blocks(plan, cells, stats)
    plan.arms["repeat"] = plan.arms["control"]
    checks.scores.check_blocks(plan, cells, stats)
    cells["manifest_sha256"]["3-repeat"] = cells["manifest_sha256"]["3-control"]
    with pytest.raises(ValueError, match="own room"):
        checks.scores.check_blocks(plan, cells, stats)
