"""Predict a Vigil trade from this guest's pockets and the public price list."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

from actor_autonomy.procurement import Exchange, Quote, quote

from .handbook import Offer, handbook


@lru_cache(maxsize=1)
def _limits():
    return {i.id: i.stack for i in handbook().items}


def valid_stack(p):
    return 1 <= p.slot <= handbook().pockets and 0 < p.count <= _limits().get(p.item, 0)


@dataclass(frozen=True, slots=True)
class Bag:
    # One-based selected pocket (or zero). Empty pockets retain their place.
    slots: tuple[tuple[str, int], ...]
    selected: int = 0

    @classmethod
    def read(cls, watch):
        slots = [("", 0)] * handbook().pockets
        for p in watch.inventory:
            if not valid_stack(p) or slots[p.slot - 1][1]:
                raise ValueError("Invalid or duplicate occupied pocket")
            slots[p.slot - 1] = p.item, p.count
        if not 0 <= watch.selected <= len(slots):
            raise ValueError("Invalid selected pocket")
        return cls(tuple(slots), watch.selected)

    def total(self, item):
        return sum(n for name, n in self.slots if name == item)

    def trade(self, offer: Offer) -> Bag | None:
        """The same atomic draft as the server. Do not silently discard excess."""
        slots, selected = list(self.slots), self.selected
        for part in offer.ingredients:
            needed = part.count
            # The equipped stack is consumed before scanning the other pockets.
            indices = list(range(len(slots)))
            if selected:
                indices.insert(0, indices.pop(selected - 1))
            for i in indices:
                name, n = slots[i]
                if name != part.item:
                    continue
                taken = min(n, needed)
                slots[i] = (name, n - taken) if n > taken else ("", 0)
                if n == taken and i + 1 == selected:
                    selected = 0
                needed -= taken
                if not needed:
                    break
            if needed:
                return None
        remaining = offer.quantity
        for source in (offer.item, ""):
            for i, (name, n) in enumerate(slots):
                if source != name:
                    continue
                put = min(remaining, _limits()[offer.item] - n)
                slots[i] = (offer.item, n + put)
                remaining -= put
                if not remaining:
                    return Bag(tuple(slots), selected)
        return None


@dataclass(frozen=True, slots=True)
class Shortfall:
    coins: int
    ingredients: tuple[tuple[str, int], ...]
    fits: bool | None
    # Arguments to a single select command. Selecting the current pocket clears the hand.
    select: tuple[int, ...] = ()

    @property
    def feasible(self):
        return not self.coins and self.fits is True


def diagnose(bag: Bag, offer: Offer, coins: int) -> Shortfall:
    """Independent gaps for one offer. Capacity is unknown before missing materials arrive."""
    cost = max(0, offer.coins - coins)
    needed = Counter()
    for p in offer.ingredients:
        needed[p.item] += p.count
    deficit = tuple((k, n - bag.total(k)) for k, n in needed.items() if n > bag.total(k))
    if deficit:
        return Shortfall(cost, deficit, None)
    if bag.trade(offer) is not None:
        return Shortfall(cost, (), True)
    # A different first stack can free space. Check every occupied pocket,
    # including a toggle back to the default order. Never propose discards.
    choices = ()
    if offer.ingredients:
        choices = tuple(i for i, (_, n) in enumerate(bag.slots, 1) if n and
                        replace(bag, selected=0 if bag.selected == i else i).trade(offer) is not None)
    return Shortfall(cost, (), False, choices)


@lru_cache(maxsize=32)
def _catalog(item):
    # One engineering step in the current public rules. Purchases of
    # ingredients beyond the actual recipe cannot help to fill this order.
    relevant = {}
    offers = list(handbook().source(item))
    for _, _, offer in offers:
        for part in offer.ingredients:
            relevant[part.item] = max(relevant.get(part.item, 0), part.count)
    for component in relevant:
        offers.extend(row for row in handbook().source(component) if row[0] == "buy")
    return tuple(offers), relevant


def deal(name):
    operation, index = name.split(".")
    if operation not in ("make", "buy") or not index.isdecimal():
        raise ValueError("Invalid market exchange")
    menu = handbook().shop if operation == "buy" else handbook().recipes
    if len(index) > 2 or int(index) >= len(menu):
        raise ValueError("Unknown market exchange")
    return operation, menu[int(index)]


def acquire(bag: Bag, item: str, coins: int, *, prefer="price", direct=False) -> Quote[Bag]:
    """Plan a single acquisition. Re-evaluate from the real bag after each visit."""
    start = bag.total(item)
    catalog, needed = _catalog(item)

    def offers(stock):
        for operation, index, offer in catalog:
            if direct and (offer.item != item or operation != "buy"):
                continue
            if offer.item != item and stock.total(offer.item) >= needed[offer.item]:
                continue
            after = stock.trade(offer)
            if after is not None:
                yield Exchange(f"{operation}.{index}", "shop" if operation == "buy" else "engineer",
                               offer.coins, after)

    return quote(bag, lambda stock: stock.total(item) > start, offers,
                 budget=coins, prefer=prefer, steps=1 + sum(needed.values()), expansions=64)
