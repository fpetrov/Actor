"""Predictions use the clock and observations of one player only."""
from copy import deepcopy

import pytest

from actor_research import horizons
from test_vigil_perspectives import ROSTER, person, row


def player(ref, *entries, **kw):
    p = person(ref, *entries, **kw)
    for event in p["events"]:
        event["phase"] = "discussion" if event["voice"] == "council" else "day"
    for a in p["actions"]:
        a["phase"] = "voting"
    return p


def test_future_and_postgame_fields_never_enter_a_forecast():
    receipts = player(1, row(1, 3))["events"]
    base = horizons.predict(1, ROSTER, receipts, "evidence")
    receipts[0].update(suspect_before=2, risk_after=0., target_truth=1)
    receipts.extend(dict(day=1, phase=k) for k in ("voting", "verdict", "night", "ended"))
    receipts.append(dict(day=2, phase="day"))
    assert horizons.predict(1, ROSTER, receipts, "evidence") == base
    assert set(base) == {2, 3, 4} and set(base[4]) == set(horizons.MODELS)


def test_stranger_may_overhear_but_receipt_alone_does_not_prove_mutual_access():
    seen = player(1, row(1, 3, mode="talk"))["events"]
    predictions = horizons.predict(1, ROSTER, seen, "evidence")[2]
    assert predictions["shared"] == predictions["public"] == predictions["prior"] == predictions["before"]
    assert predictions["all_words"] != predictions["shared"]
    seen[0].update(target=2)
    predictions = horizons.predict(1, ROSTER, seen, "evidence")[2]
    assert predictions["shared"] == predictions["before"] == predictions["all_words"]
    assert predictions["public"] == predictions["prior"] != predictions["shared"]


def test_the_observer_cannot_transfer_a_private_sight():
    seen = player(1, row(1, 4, "sight_rune", mode="sight_rune"))["events"]
    predictions = horizons.predict(1, ROSTER, seen, "evidence")[2]
    assert predictions["self_projection"].suspect == 4
    for label in horizons.MODELS:
        if label != "self_projection":
            assert predictions[label].suspect == 0


def test_confirmed_pairs_only_and_no_lookup_of_the_other_clock():
    people = [player(1, row(1, 4, "sight_rune", mode="sight_rune"), ballot=4),
              player(2, ballot=0), player(3, ballot=0), player(4, ballot=1)]
    people[2]["actions"][0]["ok"] = False
    people[0]["events"][0]["revision"] = 5
    people[0]["actions"][0]["revision"] = 10
    before = deepcopy(people)
    scores = horizons.evaluate(people, "evidence")
    assert people == before
    assert scores["all"]["pairs"] == 2 and scores["all"]["abstained"] == 1
    assert scores["observer_only"]["pairs"] == scores["listener_only"]["pairs"] == 1
    assert scores["observer_only"]["self_projection_incorrect_name"] == 1
    assert scores["observer_only"]["shared_abstained"] == 1
    people[0]["actions"][0]["revision"] = 3
    with pytest.raises(ValueError, match="timeline"):
        horizons.evaluate(people, "evidence")


def test_false_suspicion_and_actual_vote_are_distinct_measures():
    guesses = horizons.predict(1, ROSTER, [], "evidence")[2]
    actual = horizons.perspectives.Estimate({1: 0., 3: 1., 4: 0.}, 3)
    groups, counts = horizons.count_pair(guesses, actual, 0, 4, own_sight=False, peer_sight=False)
    assert "mistaken" in groups and "wrong_ballot" not in groups and counts["prior_abstained"]
    groups, counts = horizons.count_pair(guesses, guesses["prior"], 3, 4, own_sight=True, peer_sight=True)
    assert "mistaken" not in groups and "wrong_ballot" in groups and "both" in groups


def test_reject_loss_and_repeated_ballots_without_picking_an_answer():
    people = [player(1, ballot=0), player(2, ballot=0), player(3), player(4)]
    people[3]["evicted"] = 1
    with pytest.raises(ValueError, match="Incomplete"):
        horizons.evaluate(people, "evidence")
    people[3]["evicted"] = 0
    people[0]["actions"] *= 2
    with pytest.raises(ValueError):
        horizons.evaluate(people, "evidence")
