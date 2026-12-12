from copy import deepcopy
from types import SimpleNamespace

import pytest

from actor_research import horizons, intentions
from actor_vigil.expectation import Intention
from test_research_horizons import player
from test_vigil_perspectives import ROSTER, row


def party():
    return [player(i, row(1, 4, subject=3), ballot=3 if i == 4 else 0) for i in ROSTER]


def test_score_an_intent_as_a_vote_forecast_even_when_the_report_is_false():
    people = party()
    data = intentions.evaluate(people, "evidence")
    rows = intentions.validate(data)
    assert rows["all"]["pairs"] == 12 and rows["all"]["voted"] == 3
    assert rows["marked"]["pairs"] == rows["false"]["pairs"] == 3
    assert rows["marked"]["declared_named"] == 3
    assert rows["truthful"]["pairs"] == 0
    people[-1]["actions"][0]["target"] = 0
    changed = intentions.validate(intentions.evaluate(people, "evidence"))
    assert changed["false"]["declared_wrong_name"] == 3


def test_unobserved_instructions_or_later_receipts_cannot_change_predictions():
    observer = party()[0]["events"]
    expected = intentions.choices(1, ROSTER, observer, "evidence")
    updated = [dict(observer[0], status="other", truth=4), dict(observer[0], phase="voting", subject=2)]
    assert intentions.choices(1, ROSTER, updated, "evidence") == expected
    assert expected[4].claim == 3 and expected[3].claim == 0


@pytest.mark.parametrize("memory", horizons.perspectives.MEMORIES)
def test_base_forecast_agrees_with_the_replayed_ledger(memory):
    p = player(1, row(1, 4, subject=3, target=1, mode="aside"), row(2, 2, subject=4),
               row(3, 3, "accuse", subject=4), memory=memory)
    a = intentions.choices(1, ROSTER, p["events"], memory)
    b = horizons.predict(1, ROSTER, p["events"], memory)
    assert all(a[k].shared == b[k]["shared"].suspect for k in a)


def test_every_pair_of_possible_predictions_and_votes_has_one_class():
    for target in (0, 1, 2, 3):
        for shared in (0, 1, 2, 3):
            for announced in (0, 1, 2, 3):
                c = intentions.score(Intention(shared, announced, 0), target)
                assert c["declared_hit"] + c["declared_wrong_name"] + c["declared_missed_name"] == 1
                assert c["declared_fixed"] - c["declared_lost"] == c["declared_hit"] - c["shared_hit"]


def test_role_is_joined_only_after_predicting_for_every_listener():
    p = party()
    p[-1]["actions"] = []
    counts = intentions.validate(intentions.evaluate(p, "evidence"))
    assert counts["all"]["pairs"] == 6 and not counts["marked"]["pairs"]
    p[1]["evicted"] = 1
    with pytest.raises(ValueError, match="Incomplete"):
        intentions.evaluate(p, "evidence")


@pytest.mark.parametrize("k,v", [
    ("voted", 7), ("names", 0), ("declared_hit", False), ("claim_fixed", 13),
    ("shared_changed", 1), ("shared_wrong_name", 12), ("broad_named", -1)
])
def test_block_mismatch_and_identity_fields_are_rejected(k, v):
    data = intentions.evaluate(party(), "evidence")
    data["all"][k] = v
    with pytest.raises(ValueError):
        intentions.validate(data)


def test_all_twelve_directed_pairs_must_include_the_marked_participant():
    row = intentions.evaluate(party(), "evidence")
    row["civilian"] = row["all"].copy()
    del row["marked"]
    with pytest.raises(ValueError, match="voter pairs"):
        intentions.validate(row)


def test_aggregate_over_independent_starts_and_verify_role_subsets():
    data = intentions.evaluate(party(), "evidence")
    plan = SimpleNamespace(seats=4, arms=["a", "b"], seeds=[1, 2])
    blocks = {arm: {str(seed): deepcopy(data) for seed in plan.seeds} for arm in plan.arms}
    report = intentions.aggregate(plan, blocks)
    assert report["primary"]["blocks"] == 2 and report["possible"] == report["groups"]["all"]["pairs"] == 48
    del blocks["a"]["2"]
    with pytest.raises(ValueError):
        intentions.aggregate(plan, blocks)
    del data["marked"]
    with pytest.raises(ValueError):
        intentions.validate(data)


def test_speech_and_ballot_factorial_changes_keep_all_four_arms_of_a_start_together():
    arms = {k: SimpleNamespace(guide=g) for k, g in (
        ("rules", "rules"), ("speech", "transfer_speech"),
        ("ballot", "transfer_ballot"), ("both", "transfer_both"))}
    plan = SimpleNamespace(seats=4, arms=arms, seeds=[101, 102])
    runs = {}
    for k in arms:
        group = party()
        if k in ("ballot", "both"):
            group[-1]["actions"][0]["target"] = 0
        runs[k] = {str(n): intentions.evaluate(group, "evidence") for n in plan.seeds}
    report = intentions.aggregate(plan, runs)["transfer"]
    assert report["false"]["rules"]["voted"] == 6
    assert report["false"]["ballot"]["voted"] == 0
    assert report["contrasts"]["speech"]["delta"] == report["contrasts"]["interaction"]["delta"] == 0
    assert report["contrasts"]["ballot"]["delta"] == -.5
    arms["both"].guide = "rules"
    with pytest.raises(ValueError, match="conditions"):
        intentions.aggregate(plan, runs)
