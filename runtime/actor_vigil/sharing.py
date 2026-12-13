"""Exchange a spare by ordinary drop and pickup. No mailboxes, gifts or remote inventory access."""
from __future__ import annotations

from typing import Literal, Self

from actor_runtime.skills import SkillError, SkillModel
from pydantic import Field, model_validator

from . import pb
from .actions import Action, perform
from .clarification import DIRECT
from .dialogue import EXCHANGE, normalize
from .handbook import handbook
from .play import BEAST, Destination, distance

ITEM = "Bandage"
REQUEST = EXCHANGE["spare"]
PROMISE = EXCHANGE["lay"]
CONTACT = 38.
# The drop point is at most 14 px from the giver. A nearby pile can merge.
DROP = 15.
LIFETIME = 4.
ECHO_WAIT = 1.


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


def trusted(book, ref):
    return ref in book.others and book.trust(ref) >= .45 and book.risk(ref) < .50 and ref not in book.direct


class Exchange:
    """At most one request and one donation per watch day. Never access the other player's bag."""

    def __init__(self):
        self.ticket = None
        self.cancelled = 0
        self.offered = 0
        self.wait_until = 0.

    def fields(self, v, book, facts, recent, now):
        w = v.watch
        if not book or book.cursed or not w.HasField("earshot"):
            return {}
        if (not safe(v) or recent["heard_request"] or recent["heard_danger"]
                or v.phase == "day" and .56 <= w.clock < handbook().clock.night):
            # Never revive an existing agreement after an interruption.
            self.cancelled = book.last
            return {}
        pending = agreement(v)
        if pending:
            promise, ref = pending
            person = v.person(ref)
            if (not person or person.flying or not trusted(book, ref)
                    or distance(person.at, w.position) > CONTACT):
                self.cancelled = max(self.cancelled, promise.number)
            if promise.number <= self.cancelled:
                return {}
            call = offer(v)
            if call:
                if self.ticket is None or self.ticket.receipt != call.receipt:
                    self.ticket = call
                # Never renew a spent promise with a fresh stock count.
                if self.ticket == call:
                    return dict(exchange=call.operation, exchange_ref=ref, exchange_receipt=promise.number)
            # A drop and a pickup need not be visible on the same frame.
            # Stay only briefly and don't collect the gift back.
            if promise.age < 1.2 and (promise.person == book.me or not facts["item.bandage"]):
                return dict(exchange_wait=True)
            return {}

        # A reply can only concern the last request in this pair, and can
        # use the same voice or a more private one. The request is allowed
        # to fail. No long travel, duplicate offers or sharing by a bystander.
        stock = facts["item.bandage"]
        spoken = set()
        for r in reversed(book.turns):
            if (r.day != book.day or r.mode not in (*DIRECT, "call", "council") or r.number <= self.cancelled
                    or book.me not in (r.speaker, r.target) or not 0 <= now - r.when <= 3):
                continue
            ref = r.speaker if r.speaker != book.me else r.target
            if ref in spoken:
                continue
            spoken.add(ref)
            person = v.person(ref)
            if (r.intent != "spare" or r.mode not in DIRECT or not person or person.flying or not trusted(book, ref)
                    or distance(w.position, person.at) > CONTACT or piles(v, person)):
                continue
            if r.speaker == book.me:
                if not stock and now - r.when < 1.15:
                    return dict(exchange_wait=True)
                continue
            line = "lay" if stock >= 2 else "no_spare"
            # Movement and speech read the same frame in either order.
            # Hold a new errand briefly while the promise is in flight,
            # including the cooldown before the speaker receives its echo.
            # Never renew the hold or authorize a drop from the draft.
            reserving = (line == "lay" and self.offered == r.number and now < self.wait_until
                         and not book.sent[line])
            if reserving and r.number in book.replied:
                return dict(exchange_wait=True)
            if (r.number in book.replied or book.sent[line]
                    or line == "lay" and not v.available(pb.ACTION_KIND_DROP)):
                continue
            options = reversed(DIRECT[:DIRECT.index(r.mode) + 1])
            voice = next((k for k in options if k in person.addressable), "")
            if voice:
                if now - r.when < .25:
                    return dict(exchange_wait=True)
                reply = dict(exchange_voice=voice, exchange_ref=ref, exchange_line=line, exchange_reply=r.number)
                if line == "lay" and self.offered != r.number:
                    self.offered, self.wait_until = r.number, now + ECHO_WAIT
                    reserving = True
                if reserving:
                    reply["exchange_wait"] = True
                return reply
        if (stock or len(w.inventory) >= 5 or book.sent["spare"] or
                (v.phase == "day" and (w.coins >= 3 or w.clock < .36))):
            return {}
        # Do not answer "could someone buy a bandage?" by immediately
        # asking for a bandage ourselves. Prior promises and a direct
        # request to share surplus stock still have priority above.
        if any(r.intent in ("invite_kit", "spare") and r.mode in DIRECT and r.day == book.day
               and r.target in (0, book.me) and r.called in (0, book.me)
               and r.speaker in book.others and 0 <= now - r.when <= 6
               for r in reversed(book.turns)):
            return {}
        # Prioritise visible evidence of a kit, then a prior volunteer. An
        # offer is a claim and never a fact about how many items they have.
        nearby = []
        for p in v.nearby.people:
            d = distance(w.position, p.at)
            if d > CONTACT or p.flying or not trusted(book, p.ref) or piles(v, p):
                continue
            voice = next((k for k in DIRECT if k in p.addressable), "")
            if voice:
                nearby.append((p.in_hand != ITEM, book.volunteers.get(p.ref) != "kit",
                               -book.trust(p.ref), d, p.ref, voice))
        if not nearby:
            return {}
        *_, ref, voice = min(nearby)
        return dict(exchange_voice=voice, exchange_ref=ref, exchange_line="spare", exchange_reply=0)
