from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_aid_waits as audit


def entry(revision, reason="completed", **changes):
    return dict(dict(goal="rescue", ok=reason == "completed", reason=reason, day=2, phase="night",
                     revision=revision, patient=21, seconds=.3), **changes)


def owner(ref, *actions):
    return dict(summary=dict(role="villager"), ref=ref, actions=list(actions))


def test_a_competing_success_is_counted_once_per_attempt():
    result = audit.compare([owner(1, entry(10, "observation_timeout")), owner(2, entry(14)), owner(3, entry(16))])
    assert result["timeout"] == 1 and "timeout_within_2" not in result
    assert result["timeout_within_4"] == result["timeout_within_24"] == 1
    assert result["confirmed_within_2"] == 2 and result["confirmed_us"] == 600_000
    assert audit.totals({"a": {"1": result}}, {"a": {"1": {"rescues": 2}}}) == result


@pytest.mark.parametrize("change", [dict(patient=22), dict(phase="day"), dict(day=3), dict(revision=35)])
def test_ignore_other_phases_people_retries_and_distant_decisions(change):
    result = audit.compare([owner(1, entry(10, "observation_timeout"), entry(10)), owner(2, entry(10) | change)])
    assert not any(k.startswith("timeout_within") for k in result)


def test_a_cancelled_return_can_be_followed_by_care_in_the_same_phase():
    walk = entry(7, "cancelled", goal="return", patient=0)
    assert audit.compare([owner(1, walk, entry(9), walk, entry(15, day=3))])["followed_by_care"] == 1


@pytest.mark.parametrize("changes", [
    dict(confirmed=1), dict(timeout=True), dict(returns=0), dict(arrived=2),
    dict(timeout_within_4=1), dict(confirmed_us=1), dict(note="private"),
])
def test_invalid_or_identifiable_cohorts_fail(changes):
    with pytest.raises(ValueError):
        audit.totals({"a": {"1": changes}}, {"a": {"1": {"rescues": 0}}})
