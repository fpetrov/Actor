"""First affordable plans on the same private inventory, scored after the watch."""
from __future__ import annotations

from collections import Counter
import math

from actor_vigil import inquiry, pb, supplies
from actor_vigil.handbook import handbook

from . import morning

METRICS = ("quote_holders", "first_offers", "component_offers", "different_paths",
           "different_first", "direct_unavailable", "cheaper_than_direct", "cheaper_than_visits",
           "late_offers", "direct_attempts", "recipe_attempts", "ingredient_attempts",
           "cancelled_to_vote", "funding_cards", "component_cards")
TRADES = tuple(f"funding_trade_{i}" for i in range(morning.TRADES))


class FirstOffer:
    """Observe one seat. Do not compute competing solutions during the match."""

    def __init__(self):
        self.first = None

    def __call__(self, frame, view):
        offer = frame.facts.get("procure")
        if not offer or self.first is not None:
            return
        w = view.watch
        self.first = dict(coins=w.coins, selected=w.selected, deal=offer, clock=w.clock,
                          revision=w.stamp.revision, day=w.stamp.day,
                          inventory=[dict(slot=p.slot, item=p.item, count=p.count) for p in w.inventory])


def check_assignment(players, seed, enabled):
    for i, p in enumerate(players):
        if not enabled:
            if "market_sample" in p:
                raise ValueError("Unexpected profession trial")
            continue
        sample = p.get("market_sample")
        if (not isinstance(sample, dict) or set(sample) != {"trade", "first"}
                or type(sample["trade"]) is not int or sample["trade"] != morning.trade(seed, i)):
            raise ValueError("Wrong trade for lobby position")


def inspect(offer, mode):
    # No names, hidden roles, trajectory details or outcomes enter a quotation.
    if (not isinstance(offer, dict) or set(offer) != {
            "coins", "selected", "deal", "clock", "revision", "day", "inventory"}
            or type(offer["clock"]) not in (float, int) or not math.isfinite(offer["clock"])
            or not 0 <= offer["clock"] <= .65 or type(offer["coins"]) is not int
            or not 0 <= offer["coins"] <= 1000000 or type(offer["selected"]) is not int
            or not 0 <= offer["selected"] <= handbook().pockets
            or any(type(offer[k]) is not int or offer[k] < 1 for k in ("revision", "day"))
            or not isinstance(offer["inventory"], list) or len(offer["inventory"]) > handbook().pockets):
        raise ValueError("Invalid private quote")
    for part in offer["inventory"]:
        if (type(part) is not dict or set(part) != {"slot", "item", "count"}
                or type(part["item"]) is not str or type(part["slot"]) is not int
                or type(part["count"]) is not int or not 1 <= part["count"] <= 100
                or not 1 <= part["slot"] <= handbook().pockets):
            raise ValueError("Invalid quoted pocket")
    bag = supplies.Bag.read(pb.WatchObservation(inventory=offer["inventory"], selected=offer["selected"]))
    if bag.total(inquiry.MIRROR) or bag.selected and not bag.slots[bag.selected - 1][1]:
        raise ValueError("Invalid choice of hand or already owned mirror")
    quotes = {k: supplies.acquire(bag, inquiry.MIRROR, offer["coins"],
                                  direct=k == "purchase", prefer="price" if k == "frugal" else "visits")
              for k in inquiry.MODES}
    if any(q.status == "limit" for q in quotes.values()):
        raise ValueError("Truncated search cannot establish availability")
    if not quotes[mode].path or quotes[mode].path[0].name != offer["deal"]:
        raise ValueError("First offer differs from the policy")
    direct, cheap, fast = quotes["purchase"], quotes["frugal"], quotes["express"]
    if not cheap.path or not fast.path or cheap.price > fast.price or fast.visits > cheap.visits:
        raise ValueError("Invalid comparison of feasible plans")
    def path(quote):
        return tuple(step.name for step in quote.path)
    return Counter(first_offers=1, component_offers=bool(components() & {k for k, n in bag.slots if n}),
                   different_paths=path(cheap) != path(fast),
                   different_first=cheap.path[0].name != fast.path[0].name,
                   direct_unavailable=not direct.path,
                   cheaper_than_direct=bool(direct.path and cheap.price < direct.price),
                   cheaper_than_visits=cheap.price < fast.price,
                   late_offers=offer["clock"] >= handbook().bellStart)


def components():
    recipe, = (stock for op, _, stock in handbook().source(inquiry.MIRROR) if op == "make")
    return {part.item for part in recipe.ingredients}


def counts(players):
    out = Counter(dict.fromkeys((*METRICS, *TRADES), 0))
    for p in players:
        sample = p["market_sample"]
        first, trade = sample["first"], sample["trade"]
        quoted = p["profile"].get("quotes", 0)
        if quoted:
            if p["summary"]["role"] != "villager" or p["care"] not in inquiry.MODES:
                raise ValueError("Unexpected investigation")
            out.update(quote_holders=1)
            out[TRADES[trade]] += 1
        if first is not None:
            if not quoted:
                raise ValueError("Recorded an unrequested offer")
            out.update(inspect(first, p["care"]))
        for i, a in enumerate(p["actions"]):
            if quoted and a["goal"] == "order" and a["ok"] and (a["incident"] or "").startswith("card."):
                _, _, offer = a["incident"].split(".")
                out.update(funding_cards=1, component_cards=handbook().order(trade, int(offer)).reward in components())
            if a["goal"] != "procure":
                continue
            if first is None or a["revision"] < first["revision"]:
                raise ValueError("Purchase before first recorded offer")
            op, stock = supplies.deal(a["deal"])
            if stock.item == inquiry.MIRROR:
                out["direct_attempts" if op == "buy" else "recipe_attempts"] += 1
            elif op == "buy" and stock.item in components():
                out["ingredient_attempts"] += 1
            else:
                raise ValueError("Unexpected investigation expense")
            if not a["ok"] and a["reason"] == "cancelled" and i + 1 < len(p["actions"]):
                after = p["actions"][i + 1]
                out["cancelled_to_vote"] += after["goal"] == "vote" and after["day"] == a["day"]
    return out
