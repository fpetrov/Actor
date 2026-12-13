"""Volunteering on a village street. All decisions use one personal view."""
from __future__ import annotations

from . import discussion
from .handbook import VOICE_RANGE
from .play import distance


OPEN = ("talk", "whisper")
OFFERS = {"stay": "along", "invite_kit": "accept_kit", "invite_bell": "accept_bell",
          "invite_watch": "accept_watch", "invite_order": "accept_order"}
SMALL_TALK = discussion.INVITATIONS | {"greeting", "ask_work", "ask"}
DIRECT_REQUESTS = (SMALL_TALK - {"ask"}) | {"invite_order"}
RESPONSES = frozenset(OFFERS.values()) | discussion.REPLIES | {
    "hello", "about_orders", "about_kit", "about_bell", "about_watch", "nothing",
    "unidentified", "veiled", "report", "change", "recognize", "mirror", "ready"}


def opportunity(book, nearby, now):
    """Do not turn an overheard aside, a shout or a stale greeting into a personal request."""
    if not book:
        return None
    busy, answered = set(), set()
    for row in reversed(book.turns):
        if row.day != book.day or not 0 <= now - row.when <= 6:
            continue
        if row.target and row.intent in RESPONSES:
            answered.add(row.target)
        if row.speaker in busy or row.speaker not in nearby or row.speaker not in book.others:
            continue
        if row.mode not in (*OPEN, "aside") or row.target not in (0, book.me):
            continue
        busy.add(row.speaker)
        if row.number in book.replied or row.subject or (not row.target and row.mode not in OPEN):
            continue
        if row.target:
            # Existing directed invitations have their own higher-priority path.
            if row.intent not in DIRECT_REQUESTS:
                continue
        elif (row.intent not in OFFERS and row.intent not in SMALL_TALK) or row.speaker in answered:
            continue
        if row.mode in nearby[row.speaker].addressable:
            return row
    return None


def delay(book, view, row):
    """Estimate possible co-listeners locally, with no global list of actual recipients."""
    if row.target:
        return .35
    origin = view.person(row.speaker)
    if origin is None:
        return 6.
    # Use a stable tie break even as two neighbours cross paths.
    peers = {p.ref for p in view.nearby.people if p.ref in book.others and not p.wounded
             and p.ref != row.speaker and distance(p.at, origin.at) <= VOICE_RANGE[row.mode]}
    order = sorted(peers | {book.me})
    return .38 + .63 * order.index(book.me)


def waiting(book, view, now):
    """Give a passing neighbour a brief chance to speak. Never follow on an invitation alone."""
    if not book or not book.turns or now - book.turns[-1].when > 1.5:
        return False
    nearby = {p.ref: p for p in view.nearby.people if p.ref in book.others and p.addressable}
    row = opportunity(book, nearby, now)
    return bool(row and willing_to_chat(view, row) and now - row.when < min(1.5, delay(book, view, row) + .2))


def willing_to_chat(view, row):
    # Walkers on opposite sides may both hear a greeting but no longer
    # hear one another. Prefer closer contact for a passing pleasantry.
    if (row.intent not in ("greeting", "ask_work") or row.mode != "talk" or row.target
            or not view.watch.route_remaining):
        return True
    speaker = view.person(row.speaker)
    return speaker is not None and distance(view.watch.position, speaker.at) <= 2 * VOICE_RANGE["whisper"]


def may_repeat(book, response, row):
    """Let a released volunteer take a fresh request, subject to the daily voice budget."""
    if not book.sent[response]:
        return True
    if response not in OFFERS.values() or book.sent[response] >= 2 or book.assignment:
        return False
    return not any(r.day == book.day and r.speaker == book.me and r.intent == response
                   and row.when - r.when < 5 for r in book.turns)


def response(book, view, x, row, now):
    """A true offer to help requires capacity. A refusal needs no explanation of hidden goals."""
    if now - row.when < delay(book, view, row):
        return None
    if x["danger"] or x["patient"] or x["heard_request"] or x["heard_danger"] or x["wounded"]:
        return None
    who, kind = row.speaker, row.intent
    if kind in SMALL_TALK:
        if not willing_to_chat(view, row):
            return None
        if kind == "greeting":
            return "hello"
        if kind == "ask_work":
            if book.assignment == "bell":
                return "about_bell"
            if x["item.bandage"]:
                return "about_kit"
            if x["orders"]:
                return "about_orders"
            return "about_watch"
        if kind == "ask":
            if book.direct:
                return None  # The eyewitness path controls when to confide in another traveller.
            sight = book.recent(now, "sight_beast", "sight_veiled", within=45.)
            return {"sight_beast": "unidentified", "sight_veiled": "veiled"}.get(
                sight.intent if sight else "", "nothing")
        if kind == "break_silence":
            return "listening"
        if kind == "open_floor":
            return "compare"
        return None if book.direct or book.declared else "uncertain"

    # Whispered requests never produce an answer on a wider channel.
    busy = book.assignment and not (book.assignment == "kit" and x["item.bandage"])
    if (book.cursed or busy or book.trust(who) < .45 or who in book.direct
            or x["bench"] or x["busy"] or x["bleeding"] or not x["can_move"]
            or view.nearby.partial or view.person(who).wounded):
        return "decline"
    if kind == "stay":
        return "along" if book.risk(who) < .5 and (view.phase == "night" or x["clock"] < .55) else "decline"
    if view.phase != "day":
        return "decline"
    if kind == "invite_kit":
        if x["item.bandage"]:
            return "ready"
        possible = x["coins"] >= 3 and x["clock"] < .66 and x["free"] > 0 and view.work.HasField("shop")
    elif kind == "invite_watch":
        possible = x["clock"] < .46 and 0 <= x["near.rune"] <= 460 and not book.direct
    elif kind == "invite_bell":
        possible = x["clock"] < .66 and view.work.HasField("belfry")
    else:
        possible = x["clock"] < .53 and view.work.order.HasField("destination")
    return OFFERS[kind] if possible else "decline"
