"""A common target need not be a common wound or a unique treatment."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_coverage as study


def action(patient=3, episode=1, goal="rescue", ok=True):
    return dict(patient=patient, incident=f"patient.{patient}.{episode}", goal=goal, revision=5, phase="night",
                day=1, ok=ok, reason="completed" if ok else "observation_timeout")


def guest(ref, *actions, seen=0):
    role = "villager" if ref < 4 else "vampire"
    return dict(ref=ref, actions=list(actions), profile=dict(injuries_seen=seen), speech=[],
                summary=dict(role=role, seconds=90., waits={}))


def room():
    return [guest(1, action(goal="approach"), action(ok=False), action(), action(episode=2), seen=3),
            guest(2, action(goal="approach"), action(17), seen=2), guest(3), guest(4)]


def block(players):
    return study.collect(20, "standard", players, {})


def test_independent_durations_and_a_shared_patient():
    guests = room()
    guests[1]["profile"].update(wounded=12., patient_visible=24., recoveries_seen=1)
    guests[3]["profile"].update(wounded=34.)  # excluded
    row = block(guests)
    assert (row["seen"], row["started"], row["attempted"], row["confirmed"]) == (5, 4, 3, 3)
    assert row["healthy_again"] == row["players_treated"] == row["residents_treated"] == 1
    assert row["successful_rescues"] == 3 and row["direct_interventions"] == 4
    assert row["patients_targeted"] == 2 and row["several_helpers"] == 1
    assert row["wounded_seconds"] == 12. and row["visible_seconds"] == 24. and row["civilian_seconds"] == 270.
    assert set(row) == set(study.FIELDS) and all(type(n) in (int, float) for n in row.values())
    assert block(list(reversed(guests))) == row


@pytest.mark.parametrize("patient", [0, -1, 1, True, study.play.BEAST])
def test_anonymous_self_or_missing_patient_is_ineligible(patient):
    people = room()
    people[0]["actions"] = [action(patient)]
    with pytest.raises(ValueError, match="patient"):
        block(people)


def test_unnamed_form_is_an_observed_episode_and_never_a_shared_identity():
    trip = action(study.play.BEAST, goal="approach", ok=False)
    row = block([guest(1, trip, trip, seen=1), guest(2, trip, seen=1), guest(3), guest(4)])
    assert row["started"] == row["seen"] == row["anonymous_started"] == 2
    assert row["anonymous_approaches"] == row["patient_visits"] == 3
    assert row["patients_targeted"] == row["several_helpers"] == row["players_treated"] == 0
    cell = {k: row[k] for k in study.CHECKS}
    study.validate(row, cell, 4)
    for change in (dict(anonymous_started=0), dict(anonymous_started=3), dict(anonymous_approaches=4),
                   dict(anonymous_approaches=2), dict(patients_targeted=1), dict(several_helpers=1)):
        with pytest.raises(ValueError):
            study.validate(dict(row, **change), cell, 4)


def test_anonymous_approach_cannot_become_a_recovery_or_erase_a_distinct_patient():
    people = room()
    people[0]["actions"].append(action(study.play.BEAST, goal="approach"))
    row = block(people)
    assert row["started"] == 5 and row["anonymous_started"] == 1
    assert row["patients_targeted"] == 2 and row["several_helpers"] == 1
    assert row["successful_rescues"] == 3
    study.validate(row, row, 4)
    people[0]["actions"].append(action(study.play.BEAST, ok=False))
    with pytest.raises(ValueError, match="patient"):
        block(people)


@pytest.mark.parametrize("incident", ["patient.7.1", "patient.3.0", "patient.3.01", "patient.3.4",
                                      "patient.3.1.2", "patient.3.-1", "patient.3.²", None])
def test_require_observer_scoped_episode(incident):
    people = room()
    people[0]["actions"][0]["incident"] = incident
    with pytest.raises(ValueError):
        block(people)


@pytest.mark.parametrize("change", [dict(wounded=True), dict(wounded=91.), dict(patient_visible=float("nan")),
                                   dict(injuries_seen=1), dict(recoveries_seen=4)])
def test_bad_timing_or_counts_do_not_reach_the_report(change):
    people = room()
    people[0]["profile"].update(change)
    with pytest.raises(ValueError):
        block(people)


def test_count_each_watch_and_require_matching_denominators_and_measurements():
    plan = SimpleNamespace(seeds=[20, 21], seats=4, arms={"standard": None})
    active = block(room())
    empty = block([guest(i) for i in (1, 2, 3, 4)])
    cells = {seed: {k: row[k] for k in study.CHECKS} for seed, row in [("20", active), ("21", empty)]}
    source = {"standard": {"counts": dict(cells["20"], care_games=2, villagers=6, civilian_seconds=540.)}}

    def run(**changes):
        rows = {"20": dict(active, **changes), "21": empty}
        return study.calculate("care", plan, {"standard": rows}, {"standard": cells}, source)["arms"]["standard"]

    result = run()
    assert result["rooms"] == 2 and result["rooms_with_treatment"] == 1
    assert result["distinct_treated"] == 2 and result["repeats"] == 1
    assert result["players_treated"] == 1  # Count the same patient once in each watch.
    for change in (dict(civilian_seconds=260), dict(players_treated=3), dict(patient_visits=0), dict(villagers=2),
                   dict(confirmed=0), dict(wounded_seconds=300), dict(several_helpers=3), dict(started=1),
                   dict(confirmed=True), dict(started=4.0), dict(seen=3), dict(person=7)):
        with pytest.raises(ValueError):
            run(**change)
    del cells["21"]
    with pytest.raises(ValueError, match="Missing"):
        run()


def test_a_distinct_player_on_each_watch_and_no_extra_marker():
    active = study.collect(20, "standard", room(), {"aid_window": True})
    plan = SimpleNamespace(seeds=[20, 21], seats=4, arms={"standard": None})
    cells = {str(s): {k: active[k] for k in study.CHECKS} for s in plan.seeds}
    source = dict({k: 2*n for k, n in cells["20"].items()}, care_games=2, villagers=6, civilian_seconds=540.)
    blocks = {"standard": dict.fromkeys(cells, active)}
    report = study.calculate("response", plan, blocks, {"standard": cells}, {"standard": {"counts": source}})
    assert report["arms"]["standard"]["players_treated"] == 2
    with pytest.raises(ValueError, match="protocol"):
        study.design("channels")


def timed(*members):
    return study.collect(20, "monitor", list(members), {"aid_window": True})


def test_historical_treatment_of_visible_form_is_not_an_identified_patient_or_a_repeat():
    beast = study.play.BEAST
    row = timed(guest(1, action(beast, goal="approach", ok=False), action(beast), action(9), seen=2),
                guest(2, action(beast), action(9), seen=2), guest(3), guest(4))
    cell = {k: row[k] for k in study.CHECKS}
    assert row["anonymous_started"] == row["anonymous_attempted"] == row["anonymous_confirmed"] == 2
    assert row["anonymous_successes"] == 2 and row["anonymous_approaches"] == 1
    assert row["patients_targeted"] == row["several_helpers"] == 1
    # Preserve the old off-roster count until the original receipt is checked.
    assert row["resident_rescues"] == row["successful_rescues"] == 4
    plan = SimpleNamespace(seeds=[20], seats=4, arms={"monitor": None})
    totals = dict(counts=dict(cell, care_games=1, villagers=3, civilian_seconds=270.))
    result = study.calculate("response", plan, {"monitor": {"20": row}},
                             {"monitor": {"20": cell}}, {"monitor": totals})["arms"]["monitor"]
    assert result["distinct_treated"] == result["residents_treated"] == result["repeats"] == 1
    assert result["off_roster_rescues"] == 4 and result["resident_rescues"] == 2
    assert result["anonymous_successes"] == 2 and result["rooms_with_treatment"] == 1


def test_direct_success_without_any_approach_is_a_room_with_treatment():
    beast = study.play.BEAST
    row = timed(guest(1, action(beast, ok=False), action(beast), seen=1), guest(2), guest(3), guest(4))
    assert row["anonymous_started"] == row["anonymous_attempted"] == row["anonymous_confirmed"] == 1
    assert not row["residents_treated"] and not row["players_treated"] and row["anonymous_interventions"] == 2
    assert row["anonymous_approaches"] == 0 and row["confirmed"] == 1
    cell = {k: row[k] for k in study.CHECKS}
    study.validate(row, cell, 4, timed=True)
    for changed in (dict(anonymous_confirmed=0), dict(anonymous_started=0), dict(anonymous_successes=2),
                    dict(anonymous_approaches=1), dict(anonymous_attempted=0), dict(anonymous_interventions=3),
                    dict(anonymous_successes=True), dict(anonymous_interventions=0), dict(residents_treated=1)):
        with pytest.raises(ValueError):
            study.validate(dict(row, **changed), cell, 4, timed=True)
    with pytest.raises(ValueError):
        study.validate(row, cell, 4)


def test_timed_design_cannot_use_an_earlier_row_without_direct_appearance_counts():
    row = block(room())
    cell = {k: row[k] for k in study.CHECKS}
    assert study.design("care")["study"] == "vigil.coverage.v2"
    assert study.design("response")["study"] == "vigil.coverage.v3"
    with pytest.raises(ValueError, match="coverage"):
        study.validate(row, cell, 4, timed=True)
