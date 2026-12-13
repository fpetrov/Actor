"""Prepared seconds are additive across groups only with a common denominator."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_spillover as study


def observation(n=1):
    return dict(eligible=dict(n=n, ready=20*n, work=100*n, kit=50*n),
                others=dict(n=3-n, ready=10*(3-n), work=50*(3-n), kit=10*(3-n)))


def cell(row):
    return dict(opening_choices=row["eligible"]["n"],
                **{f"morning_{k}_s": round(sum(r[k] for r in row.values()) / 30, 6) for k in study.MEASURES})


def test_weight_by_room_and_preserve_unchosen_participants():
    rows = [observation(1), observation(2)]
    out = study.summarize(rows)
    assert out["eligible"]["per_member_s"]["ready"] == 2
    assert out["others"]["per_member_s"]["ready"] == 1
    assert out["eligible"]["per_village_s"]["ready"] == 1
    assert out["others"]["per_village_s"]["ready"] == .5
    assert out["others"]["people"] == 3
    assert out["others"]["starts"] == 2


@pytest.mark.parametrize("n,empty", [(0, "eligible"), (3, "others")])
def test_empty_observed_stratum_does_not_artificially_improve_per_member_score(n, empty):
    row = observation(n)
    study.validate(row, cell(row))
    group = study.summarize([row])[empty]
    assert group["per_member_s"]["ready"] is None
    assert group["per_village_s"]["ready"] == 0
    average = study.summarize([row, observation(1)])[empty]
    assert average["starts"] == 1


@pytest.mark.parametrize("changes", [
    {"n": True}, {"kit": -1}, {"n": 1.}, {"n": 0}, {"kit": 451}, {"ready": 60},
    {"kit": 450, "work": 450, "ready": 0}, {"seat": 1}, {"ready": 10},
])
def test_refuse_inconsistent_ticks_and_identifiers(changes):
    row = observation()
    summary = cell(row)
    row["eligible"].update(changes)
    with pytest.raises(ValueError):
        study.validate(row, summary)


def test_reconcile_groups_with_all_scores_and_detect_unequal_access():
    plan = SimpleNamespace(seats=4, seeds=[5, 7], arms={"a": {}, "b": {}})
    blocks = dict(a={"5": observation(), "7": observation(2)}, b={"5": observation(), "7": observation(0)})
    cells = {a: {s: cell(row) for s, row in entries.items()} for a, entries in blocks.items()}
    totals = {a: {"counts": dict(games=2, morning_seats=6, morning_eligible=n,
                                 morning_kit=50*n+10*(6-n), morning_ready=20*n+10*(6-n),
                                 morning_work=100*n+50*(6-n))} for a, n in [("a", 3), ("b", 1)]}
    def report():
        return study.calculate("morning", plan, blocks, cells, totals)
    out = report()
    assert out["equal_counts"] == 1
    assert out["arms"]["b"]["by_eligible"]["0"]["eligible"]["starts"] == 0
    totals["a"]["counts"]["morning_ready"] -= 1
    with pytest.raises(ValueError, match="Different morning totals"):
        report()
    del blocks["a"]["5"]
    with pytest.raises(ValueError, match="Missing opening watch"):
        report()


def test_membership_requires_an_actual_first_decision_and_excludes_the_marked_player():
    choices = ["provision"] * 6
    def player(seat, role, chosen=None):
        samples = [[i, 3 if i else 0] for i in range(0, 451, 10)]
        return dict(first_jobs=choices, morning=dict(role=role, trade=seat, chosen=chosen, samples=samples),
                    summary=dict(role=role), actions=[dict(goal="provision")],
                    learn=dict(transitions=[dict(action="provision", legal=study.morning.ACTIONS)],
                               decisions=[dict(source="local")]))
    people = [player(0, "villager", "provision"), player(1, "werewolf"),
              player(2, "villager"), player(3, "villager")]
    result = study.collect(6, "provision", people, dict(first_jobs=choices))
    assert result == dict(eligible=dict(n=1, kit=440, ready=440, work=440),
                          others=dict(n=2, kit=880, ready=880, work=880))
    people[0]["actions"][0]["goal"] = "order"
    with pytest.raises(ValueError, match="executed goal"):
        study.collect(6, "provision", people, dict(first_jobs=choices))
