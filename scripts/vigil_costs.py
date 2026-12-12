"""Exact first-day price comparison on the public two-order Vigil catalogue."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys
from time import perf_counter_ns

from actor_autonomy import procurement
from actor_research import artifacts as files
from actor_vigil import handbook as rules, supplies


def after_card(order, cash, inventory, max_spend):
    stock = inventory.copy()
    for step in order.steps:
        if step.action == "Supply":
            if stock[step.supply]:
                stock[step.supply] -= 1
            else:
                # Fixed market-only field skill. Exclude workshop awards,
                # cache luck, exchanges with others and later days.
                shop = [o for op, _, o in rules.handbook().source(step.supply) if op == "buy"]
                if not shop or shop[0].coins > min(max_spend, cash):
                    return None
                cash -= shop[0].coins
                stock[step.supply] += shop[0].quantity - 1
    stock[order.reward] += 1
    return cash + order.coins, +stock


def evaluate(item, ceiling):
    h = rules.handbook()
    if h.dailyOrders != 2 or any(len(t.orders) != 8 for t in h.trades):
        raise ValueError("Revisit the card generator and stride assumptions")
    modes = ("direct", "price", "visits")
    prices = {mode: Counter() for mode in modes}
    kit_price = next(o.coins for o in h.shop if o.item == "Bandage")
    rows, totals, durations = [], Counter(), []
    for trade in h.trades:
        for first, card in enumerate(trade.orders):
            start = after_card(card, h.initialCoins, Counter(), ceiling)
            for stride in (1, 3, 5, 7):
                second = (first + stride) % 8
                state = start and after_card(trade.orders[second], *start, ceiling)
                row = dict(trade=trade.id, first=first, second=second, quotes={})
                rows.append(row)
                if state is None:
                    totals["field_unavailable"] += 1
                    continue
                cash, stock = state
                assert len(stock) <= h.pockets
                bag = supplies.Bag(tuple(sorted(stock.items())) + (("", 0),) * (h.pockets - len(stock)))
                row.update(coins=cash, items=stock)
                totals["field_possible"] += 1
                for mode in modes:
                    before = perf_counter_ns()
                    q = supplies.acquire(bag, item, cash, direct=mode == "direct",
                                         prefer="price" if mode == "price" else "visits")
                    durations.append((perf_counter_ns() - before) / 1e3)
                    if q.status == "limit":
                        raise RuntimeError("Cannot treat an exhausted search budget as infeasibility")
                    if q.status != "found":
                        continue
                    assert q.path and q.price <= cash and q.path[-1].after.total(item) > bag.total(item)
                    prices[mode].update(possible=1, spend=q.price, visits=q.visits, actions=len(q.path),
                                        also_kit=int(bool(stock["Bandage"] or cash - q.price >= kit_price)))
                    row["quotes"][mode] = dict(cost=q.price, path=[p.name for p in q.path])
                offers = row["quotes"]
                if "direct" in offers:
                    assert "price" in offers
                    totals["save_over_direct"] += offers["direct"]["cost"] - offers["price"]["cost"]
                assert ("price" in offers) == ("visits" in offers)
    durations.sort()
    timing = {"calls": len(durations), "p50_us": durations[len(durations)//2],
              "p95_us": durations[int(.95 * len(durations))], "max_us": max(durations)}
    return rows, {**totals, **{k: dict(v) for k, v in prices.items()}}, timing


def main(output):
    item, ceiling = "MirrorCharm", 3
    run = files.Run(output, dict(study="vigil.costs.v1", target=item, max_field_spend=ceiling,
                                 rules_sha256=files.digest(rules.handbook().model_dump(mode="json"))))
    rows, comparison, timing = evaluate(item, ceiling)
    files.save(output / "offers.json", rows)
    run.finish(dict(config_sha256=run.config, pairs=len(rows), comparison=comparison),
               [sys.modules[__name__], rules, supplies, procurement, files], timing=timing)
    files.verify(output)
    print(comparison, timing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    main(parser.parse_args().output)
