"""The cross-version exception covers one fixed social training contract."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_guides as guides
import vigil_matrix as vm

FIT = ROOT / "docs/research/results/vigil-social-fit"
SOURCE = vm.files.read_json(FIT / "config.json")
TARGET = {**SOURCE["build"], "assembly": "d" * 64}


def bundle(mode, **kwargs):
    return guides.Bundle(mode, **{**dict(fitted=FIT, test=[1500], seats=4, build=TARGET), **kwargs})


@pytest.mark.parametrize("mode", ["transfer_speech", "transfer_ballot", "transfer_both"])
def test_pinned_transfer_never_adds_a_teacher(mode):
    advisor = bundle(mode)
    assert not guides.required(mode) and not advisor.teachers
    assert advisor.identity == dict(guide=mode, training_build=SOURCE["build"], fit_sha256=guides.ORIGIN,
                                    model_sha256=guides.WEIGHTS, situations_sha256=guides.SITUATIONS,
                                    scope=guides.TRANSFER[mode])
    choices, count = advisor.seat(1, 2)
    for key, expected in (("vote_one", "speaker"), ("regroup", "silence")):
        actions = guides.counsel.SITUATIONS[key].actions
        allowed = mode == "transfer_both" or (mode == "transfer_ballot") == key.startswith("vote_")
        result = choices.select(key, actions, actions[0], len(choices.decisions) + 1)
        assert result == (expected if allowed else None)
    player = dict(advice=choices.decisions, sources=dict(count))
    guides.check_scope(mode, player)
    if mode != "transfer_both":
        outside, = [d for d in player["advice"] if d["action"] is None]
        player["sources"]["outside_scope"] -= 1
        with pytest.raises(ValueError, match="counter"):
            guides.check_scope(mode, player)
        outside["action"] = outside["default"]
        with pytest.raises(ValueError, match="proposal"):
            guides.check_scope(mode, player)


@pytest.mark.parametrize("name", ["ORIGIN", "WEIGHTS", "SITUATIONS"])
def test_no_implicit_transfer_for_normal_fit_or_changed_contract(monkeypatch, name):
    for mode in ("q", "q_speech", "q_ballot"):
        with pytest.raises(ValueError, match="build"):
            bundle(mode)
        assert bundle(mode, build=SOURCE["build"]).identity["guide"] == mode
    for inputs in (dict(build=SOURCE["build"]), dict(build=None), dict(seats=3), dict(test=[800, 1500])):
        with pytest.raises(ValueError):
            bundle("transfer_both", **inputs)
    monkeypatch.setattr(guides, name, "0" * 64)
    with pytest.raises(ValueError, match="Transfer"):
        bundle("transfer_both")


def test_factorial_groups_only_the_registered_controls():
    panel = vm.Panel.model_validate_json((ROOT / "experiments/vigil-social/transfer.json").read_text())
    assert len(list(panel.order())) == 48
    data = {a: (None, {i: dict(count=x) for i in panel.seeds})
            for a, x in dict(rules=0, speech=1, ballot=2, both=5).items()}
    scored = vm.transfer_effects(panel, data)["guide"]
    assert scored["arms"] == ("rules", "speech", "ballot", "both")
    contrasts = scored["contrasts"]["count"]
    assert {k: r["delta"] for k, r in contrasts.items()} == dict(first=2., second=3., interaction=2.)
    panel.arms["ballot"] = panel.arms["ballot"].model_copy(update=dict(memory="recent"))
    assert vm.transfer_effects(panel, data) == {}
