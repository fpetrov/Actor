from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_retreat as study


def action(tick, name, patient=3, result="completed", wound="patient.3.1"):
    return dict(day=1, phase="night", revision=tick, goal=name, patient=patient, reason=result,
                seconds=.4, ok=result == "completed", incident=wound)


def sample(*jobs, heard=True, incident=True, shift=True):
    vote = dict(action(10, "vote"), phase="voting")
    danger = dict(day=1, revision=11, phase="night", source=2, voice="call", intent="danger",
                  suspect_before=0, suspect_after=0)
    seen = dict(danger, revision=12, source=4, voice="sight_change", intent="sight_change", suspect_after=4)
    start = action(15, "approach", result="cancelled")
    if not incident:
        del start["incident"]
    events = ([danger] if heard else []) + ([seen] if shift else [])
    return [dict(ref=1, summary={"role": "villager"}, events=events,
                 actions=[vote, start, *jobs]), dict(ref=2, summary={"role": "werewolf"})]


def check(row, transitions=1):
    study.validate(row, dict(words={"approach": transitions}, sights={"approach": 0}))


@pytest.mark.parametrize("tick,category", [
    (10, "outside"), (11, "early"), (46, "early"), (47, "middle"), (82, "middle"),
    (83, "late"), (118, "late"), (119, "outside"),
])
def test_age_uses_nonoverlapping_revision_bands(tick, category):
    assert study.age(tick, 11) == category
    assert study.age(tick, None) == "outside"


def test_count_walks_without_any_later_receipt_and_ignore_own_or_private_calls():
    for kind in ("empty", "self", "aside", "other"):
        people = sample(action(28, "shelter"), heard=kind != "empty", shift=False)
        if kind != "empty":
            people[0]["events"][0].update({"self": dict(source=1), "aside": dict(voice="aside"),
                                           "other": dict(intent="alarm")}[kind])
        row = study.measure(people)
        check(row, 0)
        assert row["outside_turn"] == row["missing"] == row["cancelled"] == 1
        assert not {"recent", "warnings", "listeners", "changed"} & set(row)


def test_earliest_and_latest_warnings_are_different_questions():
    people = sample(action(28, "shelter"), action(100, "approach"), action(112, "rescue"))
    people[0]["events"].append(dict(people[0]["events"][0], revision=99, suspect_before=4, suspect_after=4))
    row = study.measure(people)
    check(row)
    assert row["early_turn"] == row["late"] == row["listeners"] == row["same_walk"] == 1
    assert row["recent"] == row["warnings"] == 2 and row["recent_turn"] == 1
    assert row["same_incident"] == 1 and "immediate" not in row


def test_later_injury_cannot_count_as_help_on_the_initial_visit():
    jobs = [action(17, "shelter"), action(19, "rescue", wound="patient.3.2")]
    strict = study.measure(sample(*jobs))
    check(strict)
    assert strict["same_aid"] == 1 and not {"same_incident", "same_person"} & set(strict)
    earlier = study.measure(sample(*jobs, incident=False))
    check(earlier)
    assert earlier["same_person"] == 1 and "same_incident" not in earlier
    absent = study.measure(sample(action(17, "rescue", result="failed")))
    check(absent)
    assert "immediate" not in absent and "same_incident" not in absent
    direct = study.measure(sample(action(16, "rescue")))
    check(direct)
    assert direct["same_incident"] == direct["immediate"] == 1 and not direct.get("turned")


@pytest.mark.parametrize("change", [
    dict(starts=True), dict(changed_known=3), dict(recent=2), dict(early_turn=2),
    dict(sheltered=2), dict(missing=1), dict(changed=3), dict(same_person=1), dict(immediate=1),
    dict(secret="private"), dict(warnings=0), dict(cancelled_us=500_000_000), dict(turned=2),
])
def test_no_unbound_or_inconsistent_public_fields(change):
    row = study.measure(sample(action(19, "shelter"), action(24, "rescue")))
    with pytest.raises(ValueError):
        check({**row, **change})


def test_no_joins_across_unknown_wounds_or_mismatched_history():
    people = sample()
    with pytest.raises(ValueError):
        check(study.measure(people), 0)
    people[0]["actions"][1]["incident"] = "patient.2.1"
    with pytest.raises(ValueError):
        study.measure(people)
    with pytest.raises(ValueError):
        study.measure(sample(action(12, "return")))
