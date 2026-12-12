from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_costs


def test_all_public_order_pairs_and_held_kit_are_counted_once():
    rows, comparison, profile = vigil_costs.evaluate("MirrorCharm", 3)
    assert len({(r["trade"], r["first"], r["second"]) for r in rows}) == len(rows) == 192
    assert all((r["first"] - r["second"]) % 2 for r in rows)
    assert comparison["field_possible"] + comparison["field_unavailable"] == 192
    assert comparison["direct"]["possible"] == sum(r.get("coins", 0) >= 13 for r in rows)
    assert comparison["visits"]["possible"] == comparison["price"]["possible"]
    assert comparison["price"]["possible"] > comparison["direct"]["possible"]
    assert comparison["price"]["also_kit"] >= comparison["visits"]["also_kit"]
    assert comparison["visits"]["visits"] < comparison["price"]["visits"]
    assert profile["calls"] == 3 * comparison["field_possible"]
    assert all(q["cost"] <= r["coins"] for r in rows for q in r["quotes"].values())
