"""A witness comparison must keep every other treatment fixed."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_contrasts
import vigil_matrix
import vigil_results
import vigil_social
from actor_research import artifacts


def design():
    return artifacts.read_json(ROOT / "experiments/vigil-social/witness.json")


def test_shadow_and_deployed_calls_have_exactly_the_same_settings_apart_from_use():
    p = vigil_matrix.Panel.model_validate(design())
    assert p.witness_profile == vigil_social.witness_profile().sha256
    assert list(p.order()) == list(vigil_matrix.Panel.model_validate(p.model_dump()).order())
    left, right = (p.settings(p.seeds[0], arm, {}) for arm in ("shadow", "guarded"))
    assert right == {**left, "witness": "guarded"}
    assert left["endorsement"] == "formal" and left["witness_profile"] == p.witness_profile
    assert len(list(p.order())) == 16 and set(p.seeds) == set(range(2500, 2508))
    assert set(p.seeds).isdisjoint(artifacts.read_json(ROOT / "experiments/vigil-social/channels.json")["seeds"])


@pytest.mark.parametrize("change", [
    lambda p: p.pop("witness_profile"), lambda p: p.update(witness_profile="fake"),
    lambda p: p.update(seats=6), lambda p: p.update(reference="guarded"),
    lambda p: p["arms"]["guarded"].update(guide="rules"),
    lambda p: p["arms"]["shadow"].update(memory="recent"),
    lambda p: p["arms"]["shadow"].pop("witness"),
    lambda p: p["arms"]["guarded"].update(witness="shadow"),
    lambda p: p["arms"]["guarded"].update(endorsement="both"),
    lambda p: p["arms"]["shadow"].update(conduct="attentive"),
])
def test_reject_new_brains_and_substituted_groups(change):
    raw = design()
    change(raw)
    with pytest.raises(ValueError):
        vigil_matrix.Panel.model_validate(raw)


def test_four_preselected_comparisons_with_one_paired_block_per_start():
    plan = design()
    samples = {k: {a: dict(points=[int(a == "guarded")] * 8) for a in plan["arms"]}
               for k in ("controlled_correct", "controlled_mistakes", "correct_exile", "village_win")}
    assert samples.keys() <= set(vigil_results.COMMON + vigil_results.EXTRA["witness"])
    raw = dict(config="x", metrics=samples, **plan)
    result = vigil_contrasts.witness(raw)
    assert result["comparisons"] == 4
    for row in result["families"]["ballots"].values():
        assert row["delta"] == 1 and row["holm"] == .03125 and row["better"] == 8
    samples["controlled_correct"]["shadow"]["points"][0] = 4
    with pytest.raises(ValueError):
        vigil_contrasts.witness(raw)
