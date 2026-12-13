"""Reconcile anonymous role totals with scores before exposing them offline."""
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_roles as roles
import vigil_results


def observation(monster, win, duration=70.4):
    raw = dict(seats_villager=3, alive_villager=2, won_villager=win * 3, seconds_villager=210.5,
               speeches_villager=6, private="never export me")
    for field, value in zip(roles.FIELDS, (1, 1 - win, 1, duration, 0), strict=True):
        raw[field + "_" + monster] = value
    return raw


def fixture(marked=("werewolf", "vampire")):
    plan = SimpleNamespace(arms=["a", "b"], seeds=[1, 2], seats=4, seconds=120)
    records, blocks, cells, totals = {}, {}, {}, {}
    for i, arm in enumerate(plan.arms):
        blocks[arm] = {str(j): observation(role, i) for j, role in enumerate(marked, 1)}
        sums = Counter()
        for row in blocks[arm].values():
            sums.update({k: v for k, v in row.items() if k != "private"})
        records[arm] = dict(counts=sums)
        cells[arm] = {str(j): dict(village_win=i, civilian_survival=.666667) for j in plan.seeds}
        totals[arm] = dict(counts=dict(people=8, village_wins=i * 2, person_s=561.8, lines=12, civilian_survivors=4))
    return plan, blocks, records, cells, totals


def test_only_public_counts_and_distinct_denominators():
    result = roles.project(*fixture())
    assert result["villager"]["b"] == dict(starts=2, wins=2, seats=6, alive=4, seconds=421, lines=12)
    assert result["werewolf"]["a"] == dict(starts=1, wins=1, seats=1, alive=1, seconds=70.4, lines=0)
    assert result["vampire"]["b"] == dict(starts=1, wins=0, seats=1, alive=1, seconds=70.4, lines=0)
    assert "private" not in str(result)


def test_do_not_impute_an_unseen_role_or_discard_silent_roles():
    result = roles.project(*fixture(("vampire", "vampire")))
    assert set(result) == {"vampire", "villager"}
    assert result["vampire"]["a"]["lines"] == 0
    assert result["vampire"]["a"]["starts"] == 2


@pytest.mark.parametrize("mutation", [
    lambda b, r, c, t: b.pop("a"),
    lambda b, r, c, t: b["a"].pop("1"),
    lambda b, r, c, t: b["a"]["1"].pop("speeches_werewolf"),
    lambda b, r, c, t: b["a"]["1"].update(alive_villager=True),
    lambda b, r, c, t: b["a"]["1"].update(alive_villager=4),
    lambda b, r, c, t: b["a"]["1"].update(speeches_vampire=1),
    lambda b, r, c, t: b["a"]["1"].update(won_villager=1),
    lambda b, r, c, t: b["a"]["1"].update(seconds_villager=float("nan")),
    lambda b, r, c, t: b["a"]["1"].update(seconds_villager=364),
    lambda b, r, c, t: b["a"]["1"].update(seats_villager=2),
    lambda b, r, c, t: b["a"]["1"].update(seconds_werewolf=-1),
    lambda b, r, c, t: b["a"]["1"].update(speeches_werewolf=0.5),
    lambda b, r, c, t: c["a"]["2"].update(village_win=1),
    lambda b, r, c, t: c["b"]["1"].update(village_win=True),
    lambda b, r, c, t: c["a"]["1"].update(civilian_survival=float("nan")),
    lambda b, r, c, t: c["b"]["2"].update(civilian_survival=.666665),
    lambda b, r, c, t: r["a"]["counts"].update({"seconds_vampire": .0001}),
    lambda b, r, c, t: r["b"]["counts"].update({"alive_villager": 1}),
    lambda b, r, c, t: t["a"]["counts"].update(lines=14),
    lambda b, r, c, t: t["b"]["counts"].update(person_s=561.79),
])
def test_invalid_seats_or_inconsistent_independent_totals(mutation):
    plan, *inputs = fixture()
    mutation(*inputs)
    with pytest.raises(ValueError):
        roles.project(plan, *inputs)


def test_aggregate_counts_can_match_even_when_assignments_were_swapped():
    plan, blocks, *rest = fixture()
    blocks["b"]["1"], blocks["b"]["2"] = blocks["b"]["2"], blocks["b"]["1"]
    with pytest.raises(ValueError, match="marked role changed"):
        roles.project(plan, blocks, *rest)


def test_roles_are_bound_to_original_score_and_source_assembly():
    root = vigil_results.DOCS / "results"
    name = "vigil-channels"
    cfg = roles.artifacts.read_json(root / name / "config.json")
    plan = vigil_results.Panel.model_validate(cfg["panel"])
    with pytest.raises(ValueError, match="Unrelated"):
        roles.read(root, name, plan, "f" * 64, {}, {})
