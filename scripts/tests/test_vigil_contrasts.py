from itertools import product
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_contrasts as table
from actor_research import artifacts, matched


@pytest.mark.parametrize("d", ([0] * 8, [1] * 8, [1, -2, 3, 0, -1], [-8, 0, -5, 3, 1, -7]))
def test_exact_tail_includes_zeros_ties_and_negative_effects(d):
    result = matched.contrast(d, unit=3)
    total = abs(sum(d))
    extreme = sum(abs(sum(x * s for x, s in zip(d, signs))) >= total
                  for signs in product([-1, 1], repeat=len(d)))
    assert result["extreme"] == extreme and result["p"] == extreme / 2 ** len(d)
    assert result["delta"] == sum(d) / (3 * len(d))
    assert result["better"] + result["worse"] + result["tied"] == len(d)


def test_holm_step_down_includes_ties_and_never_drops():
    rows = matched.family({"b": ([1] * 6, 1), "a": ([1] * 8, 1), "c": ([-1] * 6, 1), "tie": ([0] * 5, 1)})
    assert rows["a"]["holm"] == 4 / 128
    assert rows["b"]["holm"] == rows["c"]["holm"] == 3 / 32
    assert rows["tie"]["holm"] == 1


@pytest.mark.parametrize("d", ([1], [2.1, 1], [1, False], [129, -1], [2] * 65))
def test_refuse_wrong_discrete_unit_or_sample_count(d):
    with pytest.raises(ValueError):
        matched.contrast(d)


def test_inference_is_by_start_and_preserves_the_whole_family():
    plan = artifacts.read_json(table.scores.PLANS / "agents.json")
    n = len(plan["seeds"])
    sample = dict(plan, config="d"*64, metrics={k: {a: dict(points=[int(a != "rules") / u] * n)
                  for a in plan["arms"]} for k, u in [("village_win", 1), ("correct_ballots_per_civilian", 3)]})
    outcome = table.summarize(sample)
    assert outcome["comparisons"] == 48 and min(r["holm"] for r in outcome["paired"].values()) == .375
    sample["metrics"]["correct_ballots_per_civilian"]["rules"]["points"][0] = .15
    with pytest.raises(ValueError):
        table.summarize(sample)


def test_transfer_preserves_half_units_and_controls_for_four_planned_comparisons():
    plan = artifacts.read_json(table.scores.PLANS / "transfer.json")
    n = len(plan["seeds"])
    groups = {a: dict(points=[x / 3] * n) for a, x in dict(rules=1, speech=0, ballot=3, both=3).items()}
    sample = dict(plan, config="d"*64, metrics={"correct_ballots_per_civilian": groups})
    result = table.transfer(sample)
    assert result["comparisons"] == 4
    assert {k: v["delta"] for k, v in result["paired"].items()} == pytest.approx(
        dict(speech=-1/6, ballot=5/6, ballot_minus_speech=1, interaction=1/3))
    assert result["paired"]["speech"]["holm"] == 8 / 2**n
    groups["both"]["points"].pop()
    with pytest.raises(ValueError):
        table.transfer(sample)


def test_resident_endorsement_analysis_uses_only_the_four_assigned_cells():
    plan = artifacts.read_json(table.scores.PLANS / "verdict.json")
    n = len(plan["seeds"])
    values = dict(formal=4, plain_village=0, plain_monster=5, plain_both=2, repeat=6)
    sample = dict(plan, config="a"*64,
                  metrics={"resident_correct": {k: dict(points=[v]*n) for k, v in values.items()}})
    report = table.verdict(sample)
    assert report["comparisons"] == 3 and n == 16
    assert {k: v["delta"] for k, v in report["paired"].items()} == dict(
        plain_village=-3.5, plain_monster=1.5, interaction=1)
    assert report["paired"]["plain_monster"]["holm"] == round(6 / 2**n, 10)
    sample["metrics"]["resident_correct"]["repeat"]["points"][0] = 1.5
    with pytest.raises(ValueError):
        table.verdict(sample)


@pytest.mark.parametrize("study,kind,first,second", [
    ("coordination", "correct_ballots_per_civilian", "audience", "partners"),
    ("routes", "civilian_survival", "village", "monster"),
])
def test_robustness_preserves_half_units_and_separates_repeat_and_mixed_start(study, kind, first, second):
    plan = artifacts.read_json(table.scores.PLANS / (study + ".json"))
    n = len(plan["seeds"])
    sample = dict(plan, config="f"*64, metrics={
        k: {arm: dict(points=[int(arm in (first, "repeat")) / u] * n) for arm in plan["arms"]}
        for k, u in (("village_win", 1), (kind, 3))})
    r = getattr(table, study)(sample)
    assert r["comparisons"] == 8 and r["repeat"]["village_win"]["better"] == n
    assert r["paired"]["village_win/" + first]["delta"] == .5
    assert r["paired"][kind + "/" + second]["delta"] == round(-1/6, 10)
    assert r["paired"][kind + "/interaction"]["delta"] == round(-1/3, 10)
    assert r["paired"][kind + "/joint"]["delta"] == 0
    if study == "coordination":
        sample["metrics"][kind][first]["points"][sample["seeds"].index(931)] = 1
        new = table.coordination(sample)
        assert r["excluding_mixed"] == new["excluding_mixed"]
        assert r["paired"] != new["paired"]
    else:
        assert "mixed" not in r
    sample["metrics"][kind]["repeat"]["points"][0] = 4/3
    with pytest.raises(ValueError, match="Impossible"):
        getattr(table, study)(sample)


def test_four_models_per_metric_and_no_relabelled_first_choice_controls():
    plan = artifacts.read_json(table.scores.PLANS / "families-live.json")
    models = {"smol_brief": 3, "smol": 1, "qwen": 2, "qwen_brief": 4}
    n = len(plan["seeds"])
    sample = dict(plan, config="d"*64, metrics={
        k: {a: dict(points=[v(a)] * n) for a in plan["arms"]}
        for k, v in {"nonfirst": lambda a: models.get(a, 0), "model_accepted": lambda a: 0 if a=="rules" else 6,
                     "correct_ballots_per_civilian": lambda a: 1/3 if a in models else 0,
                     "local_lines": lambda a: 9 if a in models else 8}.items()})
    report = table.families(sample)
    assert report["comparisons"] == 12 and len(report["families"]) == 3
    for row in report["families"].values():
        assert len(row) == 4 and all(x["holm"] == 8 / 2**n for x in row.values())
    assert report["families"]["position"]["nonfirst/smol_minus_qwen"]["delta"] == -1
    sample["metrics"]["nonfirst"]["first"]["points"][0] = 1
    with pytest.raises(ValueError):
        table.families(sample)


def test_standby_compares_position_to_an_equipped_person():
    plan = artifacts.read_json(table.scores.PLANS / "standby.json")
    sample = dict(plan, config="d"*64, metrics={
        k: {a: dict(points=[v]*len(plan["seeds"])) for a, v in dict(
            partners=0, repeat=1, equipped=2, standby=3).items()}
        for k in ("night_ready", "near_at_ring", "early_aid")})
    report = table.standby(sample)
    assert report["comparisons"] == 3
    assert {key: value["delta"] for key, value in report["families"]["cover"].items()} == {
        "night_ready/equipped_minus_partners": 2,
        "near_at_ring/standby_minus_equipped": 1,
        "early_aid/standby_minus_equipped": 1,
    }


def design(name, **values):
    plan = artifacts.read_json(table.scores.PLANS / (name + ".json"))
    sample = {metric: {a: dict(points=[n]*len(plan["seeds"])) for a, n in zip(plan["arms"], row, strict=True)}
              for metric, row in values.items()}
    return dict(plan, config="a"*64, metrics=sample)


@pytest.mark.parametrize("study,metric,scores,family,n,key,delta", [
    ("reword", "pledges", [2, 0, 1, 1, 3], "promises", 4, "pause_minus_passing", 2),
    ("professions", "mirror_before_vote", [0, 1, 2], "findings", 3, "frugal_minus_express", -1),
    ("care", "successful_rescues", [0, 2, 1, 1, 3, 0], "rescues", 8, "pledges_minus_total", -3),
    ("warnings", "night_turns", [3, 2, 1, 2], "retreats", 2, "heed_minus_notice", -2),
])
def test_secondary_discrete_families_are_complete_and_exclude_repeat_controls(study, metric, scores,
                                                                             family, n, key, delta):
    sample = design(study, **{metric: scores})
    report = getattr(table, study)(sample)
    rows = report["families"][family]
    assert report["comparisons"] == len(rows) == n
    assert rows[metric + "/" + key]["delta"] == delta
    assert all("repeat" not in k for k in rows)
    if study == "care":
        assert report["repeat"]["delta"] == 2
    if study == "warnings":
        assert report["repeat"]["delta"] == -1
        assert rows["night_turns/heed_minus_delayed"]["delta"] == -1
        assert rows["night_turns/heed_minus_delayed"]["assignments"] == 2**24
    sample["seeds"][-1] = sample["seeds"][0]
    with pytest.raises(ValueError):
        getattr(table, study)(sample)


def test_timing_uses_the_same_four_arms_and_keeps_the_civilian_denominator():
    sample = design("timing", village_win=[0, 1, 1, 0], correct_ballots_per_civilian=[0, 2/3, 1/3, 2/3])
    rows = table.timing(sample)["paired"]
    assert rows["village_win/replication"]["delta"] == 1
    assert rows["village_win/interaction"]["delta"] == -2
    assert rows["correct_ballots_per_civilian/interaction"]["delta"] == pytest.approx(-1/3)
    sample["metrics"]["correct_ballots_per_civilian"]["early"]["points"][0] = 4/3
    with pytest.raises(ValueError, match="eligible"):
        table.timing(sample)


def test_sharing_averages_channel_effects_without_counting_transfers_as_treatments():
    sample = design("sharing", successful_rescues=[1, 1, 0, 1])
    rows = table.sharing(sample)["paired"]
    assert rows["sharing"]["delta"] == .5 and rows["interaction"]["delta"] == 1


def test_movement_and_deadline_are_distinct_comparisons_across_fresh_starts():
    p = design("visits", quiet_delivered=(0, 1, 1, 0, 1))
    measured = table.visits(p)
    assert {k: d["delta"] for k, d in measured["paired"].items()} == dict(
        visit=1., linger=0., interaction=0.)
    assert measured["comparisons"] == 3
    p["metrics"]["quiet_delivered"]["repeat"]["points"][:] = [0] * 16
    assert table.visits(p) == measured
    p["metrics"]["quiet_delivered"]["both"]["points"][0] = 2
    with pytest.raises(ValueError, match="one delivered"):
        table.visits(p)


def readiness_panel(*, adaptive=False):
    names = ["order", "repeat", "provision", "search"] + (["adaptive"] if adaptive else [])
    metrics = {name: {a: dict(points=[n] * 4) for a in names} for name, n in (
        ("opening_choices", 2), ("morning_ready_s", 10), ("morning_kit_s", 20), ("morning_work_s", 25))}
    return dict(arms=names, seats=4, seeds=[0, 1, 2, 3], reference="order", config="a"*64, metrics=metrics)


@pytest.mark.parametrize("adaptive", (True, False))
def test_direction_counts_one_start_even_with_three_civilians_and_unequal_times(adaptive):
    panel = readiness_panel(adaptive=adaptive)
    times = panel["metrics"]["morning_ready_s"]
    times["provision"]["points"] = [10.033333, 10.066667, 10, 0]
    times["repeat"]["points"] = [0]*4
    times["search"]["points"] = [18]*4
    result = table.morning(panel)
    assert result["comparisons"] == 2 + adaptive
    assert result["seconds"]["provision"] == -2.475
    assert result["repeat"]["worse"] == 4
    family = result["families"]["direction"]
    assert "repeat" not in family and "order" not in family
    assert family["provision"]["delta"] == .25
    assert family["provision"]["tied"] == 1
    assert family["search"]["holm"] == (2 + adaptive) / 8
    if adaptive:
        assert family["adaptive"]["tied"] == 4


@pytest.mark.parametrize("measure,value", [
    ("opening_choices", 4), ("opening_choices", .5), ("morning_ready_s", 10.01),
    ("morning_ready_s", -1), ("morning_ready_s", 21), ("morning_kit_s", 8),
    ("morning_kit_s", 46), ("morning_work_s", 44),
])
def test_direction_rejects_off_grid_and_inconsistent_readiness_windows(measure, value):
    panel = readiness_panel()
    panel["metrics"][measure]["order"]["points"][0] = value
    with pytest.raises(ValueError):
        table.morning(panel)
