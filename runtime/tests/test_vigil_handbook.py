import json
from pathlib import Path
import runpy

import pytest
from pydantic import ValidationError

from actor_vigil.handbook import Handbook, handbook


def test_catalog_has_all_game_indices_and_materials():
    book = handbook()
    assert (book.initialCoins, book.pockets, book.dailyOrders) == (3, 5, 2)
    assert (book.walkSpeed, book.changedSpeed, book.roostReach) == (78., 94., 33.)
    assert [trade.id for trade in book.trades] == [
        "Lamplighter", "Baker", "Herbalist", "Miller", "BellKeeper", "Carpenter"]
    assert (len(book.items), len(book.shop), len(book.recipes), len(book.roosts)) == (16, 15, 8, 5)
    steps = 0
    for i, trade in enumerate(book.trades):
        assert len(trade.orders) == 8
        for j, order in enumerate(trade.orders):
            for k, step in enumerate(order.steps):
                current = book.card(i, j, k)
                assert current["remaining"][0]["instruction"] == step.instruction
                assert len(current["remaining"]) == len(order.steps) - k
                assert len(json.dumps(current, ensure_ascii=False).encode()) < 1600
                steps += 1
    assert steps == 151
    assert [op for op, index, data in book.source("Bandage")] == ["buy", "make"]
    assert book.source("Flour") == ()  # Field order, mill or salvage only.


@pytest.mark.parametrize("indices", [(-1, 0, 0), (0, -1, 0), (0, 0, -1), (6, 1, 2), (3, 8, 0), (3, 0, 4)])
def test_invalid_indices_cannot_retrieve_an_unrelated_card(indices):
    with pytest.raises(ValueError):
        handbook().card(*indices)


def test_reject_inconsistent_rules_and_new_fields():
    raw = handbook().model_dump(mode="json")
    raw["shop"][0]["item"] = "unknown"
    with pytest.raises(ValidationError, match="Unknown market item"):
        Handbook.model_validate_json(json.dumps(raw))
    with pytest.raises(ValidationError, match="extra_forbidden"):
        Handbook.model_validate_json(json.dumps({**raw, "hidden": 4}))
    with pytest.raises(ValidationError):
        handbook().trades[0].orders[0].coins = 100


def test_unity_receipt_must_match_packaged_rules(tmp_path):
    verify = runpy.run_path(str(Path(__file__).parents[2] / "scripts" / "verify-vigil.py"))["check_handbook"]
    assert not verify(tmp_path)
    receipt = tmp_path / "rules.json"
    receipt.write_text(handbook().model_dump_json())
    assert verify(tmp_path)
    receipt.write_text(handbook().model_copy(update={"initialCoins": 99}).model_dump_json())
    assert not verify(tmp_path)
