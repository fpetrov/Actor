"""Exchange a spare by ordinary drop and pickup. No mailboxes, gifts or remote inventory access."""
from __future__ import annotations

from typing import Literal, Self

from actor_runtime.skills import SkillError, SkillModel
from pydantic import Field, model_validator

from . import pb
from .actions import Action, perform
from .clarification import DIRECT
from .dialogue import EXCHANGE, normalize
from .play import BEAST, Destination, distance

ITEM = "Bandage"
REQUEST = EXCHANGE["spare"]
PROMISE = EXCHANGE["lay"]
CONTACT = 38.
# The drop point is at most 14 px from the giver. A nearby pile can merge.
DROP = 15.
LIFETIME = 4.


class Share(SkillModel):
    operation: Literal["give", "take"]
    receipt: int = Field(ge=1)
    target: int = Field(ge=1)
    stock: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_stock(self) -> Self:
        if (self.operation == "give" and self.stock < 2) or (self.operation == "take" and self.stock != 0):
            raise ValueError("Keep one bandage when giving and take only if empty")
        return self


def safe(v):
    w = v.watch
    return (v.phase in ("day", "night") and w.can_move and not w.out and not w.transformed and not w.changing
            and not w.wounded and not w.bleeding and not w.flight_remaining and not v.work.HasField("puzzle")
            and not v.nearby.partial and not any(p.ref == BEAST or p.wounded for p in v.nearby.people))


def agreement(v):
    """Match only two consecutive directed turns between these travellers in this listener's tail."""
    w, me = v.watch, v.watch.earshot.self
    peers = {p.ref for p in w.earshot.participants} - {me, BEAST, 0}
    later = set()
    replies = {}
    for r in reversed(w.earshot.recent):
        if (r.kind not in (*DIRECT, "call", "council") or r.day != w.stamp.day
                or not 0 <= r.age <= 7 or me not in (r.person, r.target)):
            continue
        peer = r.target if r.person == me else r.person
        if peer not in peers:
            continue
        if peer not in later:
            later.add(peer)
            if r.kind in DIRECT and normalize(r.words) in PROMISE and r.age <= LIFETIME:
                replies[peer] = r
            continue
        promise = replies.pop(peer, None)
        if (promise is not None and r.kind in DIRECT and r.person == promise.target and r.target == promise.person
                and r.number < promise.number and r.age >= promise.age and r.age - promise.age <= 3
                and DIRECT.index(promise.kind) <= DIRECT.index(r.kind) and normalize(r.words) in REQUEST):
            return promise, peer
    return None


def piles(v, peer):
    return [s for s in v.nearby.sites if s.kind == "pickup"
            and (distance(s.at, v.watch.position) <= 64 or distance(s.at, peer.at) <= 64)]


def offer(v):
    """Find one eligible owner's operation, if any. Words alone cannot trigger a pickup."""
    if len(v.watch.earshot.recent) < 2 or not safe(v):
        return None
    pair = agreement(v)
    if not pair:
        return None
    promise, ref = pair
    peer = v.person(ref)
    if not peer or peer.flying or distance(v.watch.position, peer.at) > CONTACT:
        return None
    me, stock = v.watch.earshot.self, v.total(ITEM)
    items = piles(v, peer)
    if promise.person == me:
        if stock >= 2 and not items and v.available(pb.ACTION_KIND_DROP):
            return Share(operation="give", target=ref, receipt=promise.number, stock=stock)
    elif (stock == 0 and len(v.watch.inventory) < 5 and len(items) == 1 and items[0].item == ITEM
          and items[0].quantity == 1 and distance(items[0].at, peer.at) <= DROP):
        return Share(operation="take", target=ref, receipt=promise.number, stock=0)
    return None


async def execute(player, args):
    before = player.view()
    if offer(before) != args:
        raise SkillError("exchange_changed", "No matching exchange in current view")
    if args.operation == "give":
        slot = next(p.slot for p in before.watch.inventory if p.item == ITEM and p.count)
        after = await perform(player, Action(operation="drop", slot=slot, item=ITEM))
        return after, "bandage_dropped"
    # Keep the original position. Do not chase the donor or another pile.
    at = piles(before, before.person(args.target))[0].at
    def held(v):
        return offer(v) == args and piles(v, v.person(args.target))[0].at == at
    if not before.available(pb.ACTION_KIND_PICKUP):
        await player.walk(Destination(place="point", x=at.x, y=at.y, within=12.), guard=held,
                          early=lambda v: v.available(pb.ACTION_KIND_PICKUP), confirm_stop=True, seconds=2.)
    if not held(player.view()):
        raise SkillError("exchange_changed", "The agreed item is no longer available")
    after = await perform(player, Action(operation="pickup"))
    if after.total(ITEM) != 1:
        raise SkillError("exchange_unconfirmed", "Pickup did not confirm one bandage")
    return after, "bandage_collected"
