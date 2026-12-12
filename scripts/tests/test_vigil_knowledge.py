from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_knowledge as audit


def test_unity_conditions_change_answers_without_changing_the_menu_or_exposing_results():
    tasks = audit.tasks()
    ref = tasks["state"]
    assert Counter(p[0].group for p in ref) == dict(funds=8, stack=8, recipe=8, repair=8)
    for mode, groups in tasks.items():
        assert len({c.question for g in groups for c in g}) == 64
        for pair, base in zip(groups, ref, strict=True):
            assert {c.target for c in pair} == {0, 1}
            for c, b in zip(pair, base, strict=True):
                assert c.options == b.options == pair[0].options and c.target == b.target
                assert ("available to you now" in c.question) == (mode == "options")
                assert ("stack limit" in c.question) == (mode != "state")
                assert "sha256" not in c.question
    assert audit.protocol(tasks, "-", "-")["calls_per_model"] == 512


def test_real_repair_pairs_require_opposite_remedies_and_equal_price_does_not_solve_full_bags():
    rows = audit.artifacts.read_json(audit.SOURCE / "offers.json")["states"]
    b = audit.handbook.handbook()
    for pair in audit.fixtures(rows):
        _, i, offer = next(row for row in b.source(pair.item) if row[0] == pair.op)
        a, z = rows[pair.left], rows[pair.right]
        assert not z[pair.op] & 1 << i
        if pair.group == "repair":
            assert a["coins"] + 1 == offer.coins and all(x == "None" for x in a["items"])
            assert z["coins"] >= offer.coins and "None" not in z["items"]
            assert not a["buy"] & 1 << i
        else:
            assert a[pair.op] & 1 << i
        if pair.group in ("stack", "recipe"):
            assert a["coins"] == z["coins"]
            assert "None" not in a["items"] + z["items"]
            key = "Cloth" if pair.op == "make" else pair.item
            assert key in a["items"] and key in z["items"]


def test_rotations_keep_ties_and_usage_separate_from_correctness():
    groups = audit.tasks()["card"]
    fixed = dict(tokens=37, difference=4., seconds=.05)
    rows = [[[fixed, fixed] for _ in g] for g in groups]
    report = audit.summarize(groups, rows)
    assert report["direct_tokens"] == 64 * 37 and report["cycle_tokens"] == 128 * 37
    assert report["scores"]["all"]["order_agreement"] == 0
    for arm in ("direct", "rotated", "cycle"):
        assert report["scores"]["all"][arm]["correct"] == 32
        assert report["scores"]["all"][arm]["perfect"] == 0
    for block, items in zip(groups, rows, strict=True):
        for c, item in zip(block, items, strict=True):
            item[c.target] = dict(fixed, difference=9.)
    report = audit.summarize(groups, rows)
    assert report["scores"]["all"]["cycle"]["perfect"] == 32
    assert report["scores"]["all"]["direct"]["correct"] == 32
    rows[0][0][0] = dict(fixed, difference=float("nan"))
    with pytest.raises(ValueError):
        audit.summarize(groups, rows)
