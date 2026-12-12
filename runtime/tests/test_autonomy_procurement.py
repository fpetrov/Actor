"""Cross-check the cost and visit objectives against explicit enumeration."""
import random

import pytest

from actor_autonomy.procurement import Exchange, quote


def shop(w):
    if w == 0:
        yield Exchange("ready", "counter", 13, 3)
        yield Exchange("parts", "counter", 3, 1)
        yield Exchange("scrap", "counter", 2, 2)
    if w == 1:
        yield Exchange("finish", "bench", 5, 3)
    if w == 2:
        yield Exchange("too_expensive", "bench", 20, 3)


def test_cheapest_or_fastest_within_budget_and_no_partial_on_exhaustion():
    price = quote(0, lambda x: x == 3, shop, budget=13)
    assert [e.name for e in price.path] == ["parts", "finish"]
    assert price.visits == 2 and price.price == 8
    quick = quote(0, lambda x: x == 3, shop, budget=13, prefer="visits")
    assert quick.visits == 1 and quick.price == 13
    assert quote(0, lambda x: x == 3, shop, budget=8, prefer="visits").path == price.path
    for budget, steps in ((7, 2), (8, 1)):
        q = quote(0, lambda x: x == 3, shop, budget=budget, steps=steps)
        assert q.status == "exhausted" and not q.path
    limit = quote(0, lambda x: x == 3, shop, budget=13, expansions=1)
    assert limit.status == "limit" and not limit.path
    here = quote(3, lambda x: x == 3, shop, budget=0)
    assert here.status == "found" and not here.path and here.expanded == 0


def test_allow_a_cheaper_longer_prefix_and_a_dearer_shortcut_to_the_same_state():
    menu = {
        0: (Exchange("direct", "desk", 3, 2), Exchange("voucher", "kiosk", 0, 1)),
        1: (Exchange("swap", "desk", 1, 2),),
        2: (Exchange("last", "desk", 1, 3),),
    }
    for prefer in ("price", "visits"):
        within = quote(0, lambda w: w == 3, menu.get, budget=2, prefer=prefer)
        assert within.price == 2 and within.visits == 2
        short = quote(0, lambda w: w == 3, menu.get, budget=4, steps=2, prefer=prefer)
        assert short.price == 4 and short.visits == 1


def test_graph_limits_and_invalid_inputs():
    for kw in [{"budget": -1}, {"steps": True}, {"expansions": 0}, {"prefer": "time"}]:
        with pytest.raises(ValueError, match="limits"):
            quote(0, bool, shop, **{"budget": 2, **kw})
    with pytest.raises(ValueError, match="prices"):
        Exchange("give", "desk", -1, 1)
    with pytest.raises(ValueError, match="64"):
        quote(0, bool, lambda _: (Exchange("give", "desk", 0, i) for i in range(65)), budget=0)


@pytest.mark.parametrize("prefer", ("price", "visits"))
def test_random_tiny_domains_with_cycles_and_ties(prefer):
    rng = random.Random(72213)
    for _ in range(128):
        edges = [[Exchange(f"offer{i}", rng.choice(("a", "b", "c")), rng.randrange(4), rng.randrange(6))
                  for i in range(rng.randrange(5))] for _ in range(6)]
        budget = rng.randrange(10)
        scores = []

        def key(cost, visits, steps):
            return (cost, visits, steps) if prefer == "price" else (visits, steps, cost)

        def search(i, location, cost, visits, depth):
            if i == 5:
                scores.append(key(cost, visits, depth))
            elif depth < 5:
                for e in edges[i]:
                    if cost + e.price <= budget:
                        search(e.after, e.station, cost + e.price, visits + (location != e.station), depth + 1)
        search(0, "", 0, 0, 0)
        q = quote(0, lambda i: i == 5, edges.__getitem__, budget=budget,
                  prefer=prefer, steps=5, expansions=1024)
        if scores:
            assert q.status == "found"
            assert key(q.price, q.visits, len(q.path)) == min(scores)
        else:
            assert q.status == "exhausted"
