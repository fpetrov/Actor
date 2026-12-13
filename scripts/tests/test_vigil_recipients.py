"""Historical aid can be confirmed without a recoverable patient identity."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_recipients as study

BEAST = study.play.BEAST


def action(ref, rev=10, ok=True, goal="rescue"):
    return dict(patient=ref, goal=goal, revision=rev, ok=ok, day=2, phase="night",
                seconds=.5, reason="completed" if ok else "observation_timeout")


def people(a=(), b=()):
    return [dict(ref=i, actions=rows, summary=dict(role="villager" if i < 4 else "vampire"))
            for i, rows in enumerate([a, b, [], []], 1)]


def sample():
    return people([action(BEAST, goal="approach"), action(BEAST), action(2), action(12)],
                  [action(BEAST, rev=12, ok=False), action(12, rev=10, ok=False)])


def scored():
    return dict(rescues=3, successful_rescues=3, player_rescues=1, resident_rescues=2,
                direct_interventions=5, patient_visits=1, overlap_visits=1)


def test_keep_legacy_subtotals_and_separate_the_three_outcomes():
    row = study.measure(sample())
    study.validate(row, scored())
    study.validate(row, {"rescues": 3})
    assert row == dict(approaches=1, interventions=5, guest=1, resident=1, unidentified=1,
                       anonymous_approaches=1, anonymous_interventions=2, anonymous_overlaps=1,
                       anonymous_near_completion=1)


def test_waiting_comparison_removes_only_appearance_matches():
    raw = sample()
    row = study.measure(raw, timing=True)
    original = study.waits.compare(raw)
    counts = study.named_timing({"a": {"41": row}}, {"a": {"41": original}})
    assert original["timeout_within_2"] == 2 and counts["timeout_within_2"] == 1
    assert original["timeout_within_0"] == counts["timeout_within_0"] == 1
    assert counts["confirmed"] == 2 and counts["timeout"] == 1
    assert counts["confirmed_us"] == 1_000_000
    assert set(row) == {*study.FIELDS, "named_timing"} and "patient" not in str(row)


@pytest.mark.parametrize("change", [
    dict(confirmed=1), dict(confirmed_us=1_500_001), dict(confirmed_us=True), dict(timeout=2),
    dict(timeout_within_2=2), dict(timeout_within_0=0), dict(timeout_within_4=2), dict(returns=1),
])
def test_remove_a_coherent_nested_subset_of_each_outcome(change):
    row = study.measure(sample(), timing=True)
    row["named_timing"].update(change)
    with pytest.raises(ValueError):
        study.named_timing({"a": {"1": row}}, {"a": {"1": study.waits.compare(sample())}})


@pytest.mark.parametrize("change", [
    dict(anonymous_approaches=2), dict(anonymous_near_completion=4), dict(anonymous_interventions=0),
    dict(anonymous_interventions=4), dict(unidentified=True), dict(guest=2), dict(resident=-1), dict(player=0),
])
def test_reject_impossible_or_extra_counts(change):
    with pytest.raises(ValueError):
        study.validate(dict(study.measure(sample()), **change), scored())


@pytest.mark.parametrize("change", [
    dict(overlap_visits=0), dict(successful_rescues=1), dict(rescues=True), dict(player_rescues=0),
    dict(resident_rescues=1), dict(patient_visits=0), dict(direct_interventions=4),
])
def test_trust_neither_breakdown_on_its_own(change):
    with pytest.raises(ValueError):
        study.validate(study.measure(sample()), dict(scored(), **change))


@pytest.mark.parametrize("case", [
    people([action(0)]), people([action(1)]), people([action(True)]), people([action(2, rev=0)]),
    people([action(3, ok=1)]),
])
def test_reject_non_targets_and_missing_results(case):
    with pytest.raises(ValueError):
        study.measure(case)


def test_frozen_cohorts_cover_each_registered_comparison_once():
    first, last = (set(study.GROUPS[k]) for k in ("initial", "followup"))
    assert first.isdisjoint(last) and first | last == set(study.vigil_results.EXTRA)
    assert set(study.waits.PANELS) <= first
    with pytest.raises(ValueError, match="Incomplete"):
        study.report(Path("."), "initial", {"channels": {}})
