from itertools import product

import pytest

from actor_vigil import pb
from actor_vigil.handbook import handbook
from actor_vigil.supplies import Bag, acquire, deal, diagnose


def pack(*items, selected=0):
    w = pb.WatchObservation(selected=selected)
    for slot, part in enumerate(items, 1):
        if part:
            item, qty = (part, 1) if isinstance(part, str) else part
            w.inventory.add(slot=slot, item=item, count=qty)
    return Bag.read(w)


def test_atomic_craft_can_use_freed_pocket_but_no_partial_trade():
    bag = pack("Oil", "Cloth", "Resin", "Glass", "WispSalt", selected=2)
    recipe = next(r for r in handbook().recipes if r.item == "Bandage")
    assert bag.trade(recipe) == pack("Oil", ("Bandage", 2), "Resin", "Glass", "WispSalt")
    full = pack("Oil", ("Cloth", 2), "Resin", "Glass", "WispSalt", selected=2)
    assert full.trade(recipe) is None and full.total("Cloth") == 2
    last = pack(("Bandage", 5), ("Cloth", 2), "Resin", "Glass", "WispSalt")
    assert last.trade(recipe) is None and last.total("Bandage") == 5
    # Take from the equipped stack first, even if an earlier pocket matches.
    split = pack(("Cloth", 2), "Cloth", "Bread", ("Bandage", 5), "Glass", selected=2)
    assert split.trade(recipe) == pack(("Cloth", 2), "Bandage", "Bread", ("Bandage", 6), "Glass")
    assert pack(("Cloth", 2), "Cloth", "Bread", ("Bandage", 5), "Glass").trade(recipe) is None


def test_cost_or_visits_and_never_plan_to_spend_tomorrows_wages():
    bag = pack("Copper")
    easy = acquire(bag, "MirrorCharm", 13, prefer="visits")
    assert easy.price == 13 and easy.visits == 1
    assert acquire(bag, "MirrorCharm", 12, direct=True).status == "exhausted"
    cheap = acquire(bag, "MirrorCharm", 13, prefer="price")
    assert cheap.price == 10 and cheap.visits == 2 and len(cheap.path) == 3
    assert acquire(bag, "MirrorCharm", 10, prefer="visits").path == cheap.path
    assert acquire(bag, "MirrorCharm", 9).status == "exhausted"
    assert acquire(pack("Copper", "Glass", "SilverDust"), "MirrorCharm", 3).price == 3
    assert acquire(pack("Oil", "Cloth", "Bread", "Copper", "Glass"), "MirrorCharm", 99).status == "exhausted"
    assert acquire(pack(), "Flour", 999).status == "exhausted"


@pytest.mark.parametrize("stock", (("Unknown",), (("MirrorCharm", 3),), (("Oil", 0),)))
def test_only_catalogued_stack_sizes(stock):
    with pytest.raises(ValueError):
        pack(*stock)


def test_checked_costs_against_all_public_recipes_and_all_partial_component_sets():
    h = handbook()
    for recipe in h.recipes:
        price = next(o.coins for o in h.shop if o.item == recipe.item)
        supply = {o.item: o.coins for o in h.shop}
        for counts in product(*(range(i.count + 1) for i in recipe.ingredients)):
            bag = pack(*[(i.item, n) for i, n in zip(recipe.ingredients, counts) if n])
            needed = recipe.coins + sum((i.count - n) * supply[i.item]
                                        for i, n in zip(recipe.ingredients, counts))
            expected = min(price, needed)
            q = acquire(bag, recipe.item, 100)
            assert q.status == "found" and q.price == expected
            assert acquire(bag, recipe.item, expected - 1).status == "exhausted"
            for step in q.path:
                mode, o = deal(step.name)
                assert o.coins == step.price and step.station == ("shop" if mode == "buy" else "engineer")
                assert bag.trade(o) == step.after
                bag = step.after
            assert bag.total(recipe.item)
    for key in ("none.0", "buy.-1", "make.9"):
        with pytest.raises(ValueError):
            deal(key)

def test_shortfalls_separate_cost_materials_capacity_and_toggling_the_hand():
    recipe = handbook().recipes[0]
    missing = diagnose(pack(), recipe, 0)
    assert missing.coins == 1 and missing.ingredients == (("Cloth", 1),)
    assert missing.fits is None and not missing.feasible and not missing.select
    unpaid = diagnose(pack("Cloth"), recipe, 0)
    assert unpaid.fits and not unpaid.feasible and unpaid.coins == 1
    assert diagnose(pack("Cloth"), recipe, 1).feasible
    full = pack("Cloth", ("Cloth", 2), "Bread", ("Bandage", 6), "Glass", selected=2)
    blocked = diagnose(full, recipe, 1)
    assert blocked.fits is False and not blocked.feasible and not blocked.coins and not blocked.ingredients
    assert blocked.select == (1, 2, 3, 4, 5)
    assert full.selected == 2 and full.total("Cloth") == 3
    full = pack("Oil", ("Cloth", 2), "Resin", "Glass", "WispSalt", selected=2)
    assert not diagnose(full, recipe, 1).select
