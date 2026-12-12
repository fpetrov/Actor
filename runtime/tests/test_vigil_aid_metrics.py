import pytest

from actor_research.care import counts


def choice(name, revision, patient, ok=False, *, incident=1, day=1, **extra):
    return dict(goal=name, revision=revision, patient=patient, ok=ok, day=day, phase="night",
                reason="completed" if ok else "cancelled", incident=f"patient.{patient}.{incident}", **extra)


def seat(ref, *actions):
    return dict(ref=ref, actions=actions, speech=[], profile={}, summary=dict(role="villager", seconds=60, waits={}))


def test_distinguish_shelter_same_injury_same_person_and_another_participant():
    a = seat(1, choice("approach", 4, 2), choice("rescue", 5, 2, True), choice("approach", 8, 2),
             choice("rescue", 9, 2, True, incident=2), choice("approach", 10, 6),
             choice("shelter", 12, 6), choice("approach", 16, 6, True, redirected=True),
             choice("rescue", 17, 6, True, reclaimed=True))
    data = counts([a, seat(2)])
    assert data["overlap_visits"] == 0
    assert data["patient_visits"] == 4 and data["cancel_approach"] == 3
    assert data["next_same_success"] == data["next_other_success"] == data["next_shelter"] == 1
    assert data["player_rescues"] == 2 and data["resident_rescues"] == 1
    assert data["successful_rescues"] == 3 and data["redirected_ok"] == data["reclaimed"] == 1


def test_overlaps_require_different_observers_same_phase_patient_and_a_short_window():
    left = seat(1, choice("approach", 4, 3))
    right = seat(2, choice("rescue", 28, 3, True), choice("rescue", 29, 3, True))
    assert counts([left, right])["overlap_visits"] == 1
    right["actions"][0]["day"] = 2
    assert counts([left, right])["overlap_visits"] == 0
    right["actions"][0]["day"] = 1
    right["actions"][0]["phase"] = "day"
    assert counts([left, right])["overlap_visits"] == 0
    assert counts([left])["next_missing"] == 1
    right["actions"][0]["phase"] = "night"
    right["summary"]["role"] = "vampire"
    assert counts([left, right])["overlap_visits"] == 0


def test_inconsistent_patient_or_profile_fails_closed_but_legacy_is_explicit():
    a = seat(1, choice("approach", 4, 4))
    a["actions"][0]["patient"] = 2
    with pytest.raises(ValueError):
        counts([a])
    assert counts([a], strict=False)["patient_visits"] == 1
    a["actions"][0]["patient"] = 4
    a["profile"]["helper_visible_s"] = 425
    with pytest.raises(ValueError):
        counts([a])

def test_time_in_unsuccessful_jobs_is_independent_of_the_error_category():
    from actor_research.care import delay_counts
    event = choice("rescue", 8, 2, kit_delta=0, same_wound=False, seconds=.25)
    person = seat(1, event | dict(reason="observation_timeout", seconds=2.),
                  event | dict(reason="patient_recovered"), event | dict(kit_delta=1, reason="healing_unconfirmed"),
                  event | dict(kit_delta=1, ok=True, reason="completed"),
                  event | dict(goal="approach"), event | dict(goal="shelter"))
    result = delay_counts([dict(person, aid_window=True), dict(seat(2), aid_window=True)])
    assert result["aid_confirmed_s"] == .25 and result["aid_unconfirmed_s"] == 2.5
    assert result["aid_timeouts"] == result["aid_recovered"] == result["aid_unconfirmed_spend"] == 1
    assert result["approach_changed"] == 1 and result["approach_changed_s"] == .25
    with pytest.raises(ValueError):
        delay_counts([person])


@pytest.mark.parametrize("change", [
    dict(seconds=-1), dict(seconds=True), dict(kit_delta=2), dict(kit_delta=False), dict(same_wound=1),
    dict(ok=True, reason="completed"), dict(goal="approach", kit_delta=1),
])
def test_spending_and_delay_are_checked_against_treatment(change):
    from actor_research.care import delay_counts
    row = choice("rescue", 8, 2, kit_delta=0, same_wound=True, seconds=.3)
    with pytest.raises(ValueError):
        delay_counts([dict(seat(1, row | change), aid_window=True)])
