"""Eligibility is individual. The alternate training reward belongs to the whole village."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_contrasts
import vigil_steward as study
import vigil_strategy

files = study.artifacts
matrix = study.vigil_matrix
TRAINING = ROOT / "docs/research/results/vigil-morning-fit"
SCHEDULE = ROOT / "experiments/vigil-social/steward.json"


def runs():
    return [[dict(trade=i, role="villager" if i < 3 else "vampire", ready=values[i],
                  selected=study.morning.ACTIONS[(index + i) % 3] if i < 2 else None)
             for i in range(4)] for index, values in enumerate(
                 [(0, 0, 135, 450), (45, 0, 0, 0), (90, 45, 135, 450)])]


def test_each_eligible_profession_gets_the_shared_reward_in_its_own_action_order():
    a, b = study.observations(6, runs())
    # The marked guest is absent from all returns. The third civilian had no
    # discretion but is the entire reason the first run gets 135 ticks.
    assert a.rewards == {"order": .1, "provision": 1 / 30, "search": .2}
    assert b.rewards == {"provision": .1, "search": 1 / 30, "order": .2}
    assert a.context == "trade.0" and b.context == "trade.1"
    assert a.block == b.block and a.unit != b.unit


def test_exclude_incomplete_units_but_keep_them_in_the_village_denominator():
    sample = runs()
    sample[1][0]["selected"] = None
    (b,) = study.observations(6, sample)
    assert b.rewards["search"] == 1 / 30


@pytest.mark.parametrize("change", [
    lambda rows: rows.pop(), lambda rows: rows[1].pop(),
    lambda rows: rows[0][2].update(role="vampire"), lambda rows: rows[1][0].update(trade=3),
    lambda rows: rows[1][3].update(role="werewolf"),
])
def test_reject_changed_ownership_in_assignment_triples(change):
    sample = runs()
    change(sample)
    with pytest.raises(ValueError):
        list(study.observations(6, sample))


def test_estimates_profile_and_test_recompute_from_training_only():
    report = study.fit(TRAINING)
    assert files.canonical(report) == files.canonical(
        files.read_json(ROOT / "experiments/vigil-morning/steward-fit.json"))
    assert report["matched"] == 71 and report["pooled"]["choice"] == "order"
    assert report["minimum_starts"] == 8 and report["margin_ticks"] == 15
    assert report["choices"] == ["provision"] + ["order"] * 5
    profile = vigil_strategy.compile_profile("rules", team_opening=TRAINING)
    assert profile.encode() == (ROOT / "examples/vigil/steward.json").read_bytes()
    raw = files.read_json(SCHEDULE)
    plan = matrix.Panel.model_validate(raw)
    assert study.transfer(TRAINING, study.TARGET) == raw
    assert plan.team_fit == files.digest(report)
    assert len(plan.seeds) == 16 and len(list(plan.order())) == 48
    assert {s % 6 for s in plan.seeds} == {3, 5}
    for s in plan.seeds:
        settings = plan.settings(s, "selective", study.TARGET)
        assert settings["first_jobs"] == report["choices"]
        assert "team_fit" not in settings and "opening_fit" not in settings
    matrix.check_opening(plan, study.TARGET, TRAINING)


def test_same_version_strings_or_reused_training_fields_do_not_bypass_assignment_checks():
    plan = matrix.Panel.model_validate(files.read_json(SCHEDULE))
    with pytest.raises(ValueError):
        matrix.check_opening(plan, {**study.TARGET, "assembly": "b"*64}, TRAINING)
    with pytest.raises(ValueError):
        matrix.check_opening(plan, study.TARGET, TRAINING.with_name("vigil-morning-pilot"))
    with pytest.raises(ValueError):
        vigil_strategy.compile_profile("rules", opening=TRAINING, team_opening=TRAINING)
    with pytest.raises(ValueError):
        matrix.Panel.model_validate(dict(plan.model_dump(), opening_fit=None))
    for changed in (dict(team_fit=None), dict(team_fit="1"*64), dict(seeds=list(reversed(plan.seeds))),
                    dict(order_seed=1), dict(opening_fit="2"*64)):
        with pytest.raises(ValueError):
            matrix.check_opening(plan.model_copy(update=changed), study.TARGET, TRAINING)


def sample():
    names = ("order", "provision", "selective")
    data = {k: {a: {"points": [v]*3} for a, v in zip(names, group, strict=True)} for k, group in (
        ("morning_kit_s", (14, 19, 16)), ("morning_work_s", (20, 12, 20)), ("morning_ready_s", (12, 11, 13)),
        ("opening_choices", (2, 2, 2)), ("opening_purchases", (0, 2, 1)))}
    return dict(config="0"*64, reference="order", seats=4, arms=names, seeds=[7, 8, 9], metrics=data)


def test_two_comparators_belong_to_one_direction_family_even_if_few_agents_switch():
    report = vigil_contrasts.steward(sample())
    assert report["comparisons"] == 2
    for other, amount in (("order", 1), ("provision", 2)):
        label = "selective_minus_" + other
        assert report["seconds"][label]["delta"] == amount
        assert report["seconds"][label]["ci95"] == [amount, amount]
        assert report["families"]["direction"][label]["holm"] == .5


@pytest.mark.parametrize("arm,x", [("order", 1), ("selective", 2), ("provision", 1), ("provision", 3)])
def test_actual_shopping_must_be_consistent_with_assignment(arm, x):
    panel = sample()
    panel["metrics"]["opening_purchases"][arm]["points"][0] = x
    with pytest.raises(ValueError, match="Purchases"):
        vigil_contrasts.steward(panel)


def test_group_counter_uses_the_decision_and_leaves_the_prior_room_report_intact(tmp_path, monkeypatch):
    seats = [{"morning": {"chosen": action}} for action in ["order", None, None, "provision"]]
    match = {"counts": {"morning_eligible": 2}}
    expected = {"study": "trial"}
    monkeypatch.setattr(matrix, "trajectories", lambda folder, config: (match, seats, {"source_sha256": {}}))
    monkeypatch.setattr(matrix.conversations, "summary", lambda rows: rows[0])
    files.save(tmp_path / "report.json", dict(study="trial", config_sha256=files.digest(expected), **match))
    files.save(tmp_path / "manifest.json", {})
    prior, *first = matrix.cell(tmp_path, expected)
    group, *second = matrix.cell(tmp_path, expected, group_opening=True)
    assert first == second
    assert "opening_purchases" not in prior
    assert group == dict(prior, opening_purchases=1)
