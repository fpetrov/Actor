"""Pay for a personal check using only this participant's current information."""
from __future__ import annotations

from . import keeper
from .duties import action, approach, interact, objective, pocket
from .handbook import handbook
from .play import distance
from .supplies import Bag, acquire, deal

MODES = ("purchase", "frugal", "express")
MIRROR = "MirrorCharm"
SELECT = 68
CHECK = 72


class Inquiry:
    """One owner, with forecasts cached only until coins or pockets change."""
    def __init__(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown investigation policy")
        self.mode = mode
        self._key = self._next = None
        self.queries = 0

    def offer(self, w):
        key = Bag.read(w), w.coins
        if key != self._key:
            q = acquire(key[0], MIRROR, key[1], direct=self.mode == "purchase",
                        prefer="price" if self.mode == "frugal" else "visits")
            self.queries += 1
            self._key = key
            self._next = q.path[0].name if q.path else ""
        return self._next

    def fields(self, v, book, x, y):
        if (book is None or book.cursed or v.phase != "day" or x["out"] or not book.others
                or not v.watch.HasField("earshot") or book.direct or x["wounded"] or x["bleeding"]):
            return {}
        # Public, role-independent rotation leaves other travellers free to
        # bring aid. It promises no special authority or knowledge of others.
        if x["item.mirrorcharm"]:
            return inspect(v, book)
        if (sorted(book.names).index(book.me) % 2 != 0 or y["assignment"] in ("kit", "bell")
                or x["clock"] >= .65 or book.cleared or any(
                    r.day == book.day and r.mode == "sight_veiled" for r in book.turns)):
            return {}
        offer = self.offer(v.watch)
        if offer:
            return dict(procure=offer)
        # The second card is private and unavailable before the first has
        # completed. Reconsider the need for work after each actual payment.
        if (x["clock"] < .50 and x["orders"] < handbook().dailyOrders
                and v.work.order.HasField("destination") and y["free"]):
            return dict(contract=True)
        if (x["clock"] < .525 and x["orders"] >= handbook().dailyOrders
                and y["has_work"] and y["free"] and y["day_work_ready"]
                and 11 <= x["coins"] < 13):
            return dict(earn_balance=True)
        return {}


def inspect(v, book):
    """Select a visible participant. Anonymous forms and NPCs are ineligible."""
    contacts = [(p, distance(v.watch.position, p.at)) for p in v.nearby.people
                if p.ref in book.others and p.ref not in book.cleared and not p.flying and not p.wounded]
    if not contacts or book.direct or book.cursed:
        return {}
    # Prefer a check in reach. If others raised a specific concern,
    # a check can help exonerate as well as identify. Break ties by how
    # much uncertainty checking the person can resolve.
    active = v.pocket(v.watch.selected)
    aiming = bool(active and active.item == MIRROR)
    def rank(pair):
        p, d = pair
        return (not (aiming and p.targetable), d > 35, not book.accusers(p.ref),
                abs(book.risk(p.ref) - .5), d, p.ref)
    person, steps = min(contacts, key=rank)
    return dict(check_ref=person.ref, check_near=steps <= 35, check_ready=aiming and person.targetable,
                can_approach=steps > 18)


def goals(x):
    """Each economic decision gets one verified transaction, never an open-ended script."""
    if x.get("contract"):
        work = objective("order", 1, action("field_order"), priority=28)
        yield keeper.scoped(work, f"card.{x['orders']}.{x['offer']}")
    if x.get("earn_balance"):
        yield objective("balance", 1, action("craft"), priority=27)
    if x.get("procure"):
        mode, offer = deal(x["procure"])
        visit = action("market", operation=mode, item=offer.item, max_spend=offer.coins)
        # The inventory refresh and the receipt can reach the holder in
        # either order. Seeing a viable check isn't itself an emergency.
        transaction = objective("procure", 1, visit, priority=55, interrupt_floor=CHECK)
        yield keeper.scoped(transaction, x["procure"])
    ref = x.get("check_ref", 0)
    if ref:
        slot = pocket(x, MIRROR)
        if x["check_ready"] and x["can.use"]:
            use = interact("use", item=MIRROR, slot=slot, target=ref)
            yield keeper.scoped(objective("reflect", 1, use, priority=CHECK), f"person.{ref}")
        elif x["active"] != MIRROR and x["check_near"] and x["can.select"]:
            select = interact("select", item=MIRROR, slot=slot)
            yield objective("select_mirror", 1, select, priority=SELECT, interrupt_floor=CHECK)
        elif x["can_approach"] and x["clock"] < .71:
            walk = approach("person", 17., target=ref)
            yield keeper.scoped(objective("follow_lead", 1, walk, priority=56, cooldown=1.), f"person.{ref}")
