from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_options as check


def sample():
    return check.artifacts.read_json(ROOT / "docs/research/results/vigil-options/offers.json")


def test_compare_actor_choices_and_every_pocket_to_a_disposable_unity_run():
    expected = check.artifacts.read_json(ROOT / "docs/research/results/vigil-options/report.json")
    report = check.grade(sample())
    assert report["transitions"] == expected["transitions"]
    assert report["operations"] == expected["operations"]
    assert sum(m["trials"] for m in report["operations"].values()) == 512 * 23
    for row in report["operations"].values():
        assert 0 < row["accepted_full"] < row["accepted"]
        assert row["money_only_errors"] >= row["ignoring_space_errors"] > 0


@pytest.mark.parametrize("change", [
    {"buy": 1}, {"selected": 1}, {"coins": True}, {"make": 1}, {"message": "hidden"},
    {"items": ["Bread"] * 5}, {"counts": [1] * 5},
])
def test_receipt_rejects_changed_choice_or_invalid_pocket(change):
    data = sample()
    data["states"][0].update(change)
    with pytest.raises(ValueError):
        check.grade(data)


def test_reject_changed_coin_even_when_all_choices_still_denied():
    data = sample()
    data["states"][0]["coins"] = 1
    with pytest.raises(ValueError, match="selection differs"):
        check.grade(data)


def test_explain_every_offer_in_the_unity_receipts_including_when_the_other_counter_is_closed():
    from actor_vigil.guidance import Question, rule_card

    b = check.handbook.handbook()
    for i, row in enumerate(sample()["states"], 1):
        for op, menu in (("buy", b.shop), ("make", b.recipes)):
            v = check.scene(row, op, i)
            for j, offer in enumerate(menu):
                card = rule_card(Question(topic="offer", item=offer.item), v)
                advice = card["offers"][op]
                assert advice["index"] == j
                assert advice["canTradeHere"] == bool(row[op] & (1 << j))
                assert advice["shortCoins"] == max(0, offer.coins - row["coins"])
                assert (advice["fits"] is None) == bool(advice["shortItems"])
                assert all(not other["canTradeHere"] for k, other in card["offers"].items() if k != op)
                for suggestion in advice["fitsAfterSelect"]:
                    slot = suggestion["slot"]
                    assert advice["fits"] is False and row["items"][slot - 1] == suggestion["item"]
                    selected = 0 if row["selected"] == slot else slot
                    v2 = check.scene(dict(row, selected=selected, coins=offer.coins), op, i)
                    assert j in check.actions.indexed_choices(v2)[op]


def test_every_counterfactual_trade_matches_the_independent_play_mode_receipt():
    import vigil_repairs

    receipt = check.artifacts.read_json(ROOT / "docs/research/results/vigil-repairs/advice.json")
    result = vigil_repairs.reconcile(sample(), receipt)
    for op in result["operations"].values():
        assert op["offers"] == sum(op[k] for k in (
            "accepted", "materials_short", "space_alone", "money_alone", "money_and_space"))
    assert result["operations"]["make"]["one_selection"] == 5
    assert result["operations"]["buy"]["selections_succeeded"] == 0
    assert result["attempts"] == 45522
    with pytest.raises(ValueError, match="counterfactual"):
        vigil_repairs.reconcile(sample(), dict(receipt, sha256="0" * 64))
    with pytest.raises(ValueError, match="Different market exercise"):
        vigil_repairs.reconcile(sample(), dict(receipt, version=True))
