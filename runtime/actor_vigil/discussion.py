"""Take turns on the common floor using only this participant's public history."""
from __future__ import annotations

from collections import Counter

from .dialogue import Statement


RESPONSES = {
    "open_floor": frozenset(("compare", "check_account")),
    "room_opinion": frozenset(("uncertain", "check_account")),
    "break_silence": frozenset(("listening",)),
    "ask_where": frozenset(("last_stop", "no_stop")),
}
INVITATIONS = frozenset(RESPONSES)
REPLIES = frozenset().union(*RESPONSES.values())


def ready(book, seated, now, left):
    """Leave time to read a fresh public line. Never reserve another player's turn."""
    if left < 2:
        return True
    people = set(book.names) & seated
    floor = [r for r in book.turns if r.day == book.day and r.mode == "council"
             and r.speaker in people and not r.target]
    if not floor or book.me not in people:
        return True
    last = floor[-1]
    # General invitations have a separate queue. Neither private conversations
    # nor invisible attributes can affect the order in which we give way.
    if last.intent in INVITATIONS and not last.subject:
        return True
    preferred = 0
    if last.note.concern or last.intent in ("ask_basis", "ask_opinion", "ask", "challenge", "ask_where"):
        preferred = last.subject
    if last.intent == "challenge" and not preferred:
        preferred = next((r.speaker for r in reversed(floor) if r.note.first_hand), 0)
    spoken = Counter(r.speaker for r in floor)
    order = sorted(people, key=lambda s: (s == last.speaker, s != preferred, spoken[s], s))
    # A brief clarification can come quickly. A new point following
    # a defence or a first-hand report needs a little more reading time.
    base = 1.31 if last.note.first_hand else 1.5 if last.intent in ("deny", "defend", "object") else .95
    return now - last.when >= base + .86 * order.index(book.me)


def latest(book, floor, seated, now):
    """An NPC comment doesn't take the floor from a traveller. A later player turn does."""
    last = next((r for r in reversed(floor) if r.speaker in book.names), None)
    if (last is None or last.speaker == book.me or last.speaker not in seated or last.target
            or last.subject or last.number in book.replied or not 0 <= now - last.when <= 9
            or last.intent not in INVITATIONS):
        return None
    return last


def answer(book, floor, seated, prompt, now):
    """Let a quieter player start. Later volunteers wait, then defer to a heard answer.

    The order uses only already public turns and visible participants. Personal receipt
    numbers, earlier whispers and actual hidden roles cannot rank a respondent.
    """
    roster = sorted((set(book.names) & seated) - {prompt.speaker})
    if book.me not in roster:
        return None
    spoken = Counter(r.speaker for r in floor)
    priority = sorted(roster, key=lambda peer: spoken[peer])
    rank = priority.index(book.me)
    # A brief invitation is easier to answer than weighing a suspicion.
    # Keep adjacent opportunities well separated even at eight seats.
    base = {"open_floor": 1.06, "room_opinion": 1.49, "break_silence": 1.24,
            "ask_where": 1.26}[prompt.intent]
    pause = base + .12 * (roster.index(book.me) % 3) + .38 * min(spoken[book.me], 2)
    if now - prompt.when < pause + 1.55 * rank:
        return None
    mine = {r.intent for r in floor if r.speaker == book.me}
    if len(mine & REPLIES) >= 2 or any(
            r.intent in REPLIES and 0 <= now - r.when < 5 for r in floor):
        return None
    if prompt.intent == "ask_where":
        if book.stop.place and not mine.intersection({"last_stop", "no_stop"}):
            return Statement("last_stop", place=book.stop.place)
        return None
    # Do not force an accusation or disclose an aside. A player with
    # first-hand evidence has a separate, higher priority witness turn.
    accounts = [r for r in floor if r.note.first_hand and r.subject in seated]
    if prompt.intent == "break_silence":
        intent = "listening"
    elif accounts:
        intent = "check_account"
    elif prompt.intent == "open_floor":
        intent = "compare"
    else:
        intent = "uncertain"
    if intent in mine or any(r.intent == intent and now - r.when < 15 for r in floor):
        return None
    if intent == "uncertain" and (book.direct or mine & {"accuse", "report", "change", "recognize", "mirror"}):
        return None
    return Statement(intent)


def unfinished(floor, players):
    """One question anchored to an unresolved statement in this public exchange."""
    if not floor or any(r.intent in ("ask_basis", "ask_opinion") for r in floor):
        return None
    last = next((r for r in reversed(floor) if r.speaker in players), None)
    if last is None or last.intent == "unknown" or last.intent in INVITATIONS:
        return None
    public = [r for r in floor if r.speaker in players and not r.target]
    charges = [r for r in public if r.note.concern and r.subject in players and r.subject != r.speaker]
    if not charges:
        return None
    # Ask about a bare accusation first. A witness who has already explained
    # a sighting should not have to repeat it every time the room falls quiet.
    for claim in reversed(charges):
        if claim.intent != "accuse":
            continue
        own = [r for r in public if r.speaker == claim.speaker]
        if (own[-1] is claim and len(own) <= 2
                and not any(r.note.first_hand and r.subject == claim.subject for r in own)
                and not any(r.number > claim.number and r.intent == "challenge" for r in public)):
            return "ask_basis", claim
    # Give a person who denied or challenged an accusation a chance to
    # suggest an alternative. Never nominate someone simply for being quiet.
    for reply in reversed(public):
        accused = {r.subject for r in charges if r.number < reply.number}
        if not (reply.intent == "deny" and reply.speaker in accused
                or reply.intent == "defend" and reply.subject in accused):
            continue
        own = [r for r in public if r.speaker == reply.speaker]
        if len(own) <= 2 and not any(r.note.concern or r.intent == "caution" for r in own):
            return "ask_opinion", reply
    return None


def follow_up(book, seated, now, elapsed, duration):
    """Give the floor back to a speaker, using only public timing and turns."""
    if duration < 55 or not 23 <= elapsed <= 37 or book.counts["missed"]:
        return None
    floor = [r for r in book.turns if r.day == book.day and r.mode == "council"]
    players = set(book.names) & seated
    if book.me not in players or not floor or now - floor[-1].when < 9.5:
        return None
    issue = unfinished(floor, players)
    if not issue:
        return None
    intent, point = issue
    spoken = Counter(r.speaker for r in floor)
    eligible = sorted((s for s in players if s != point.speaker and spoken[s] <= 2),
                      key=lambda s: (spoken[s], s))
    if book.me not in eligible:
        return None
    # Different listeners learn about a new line only on their next receipt.
    # No private event, personal sequence number or seat's role affects priority.
    gap = 1.6 * eligible.index(book.me)
    early = 23.5 + .83 * (sorted(players).index(point.speaker) % 4)
    # Give each person a short, separate opportunity. On a late wake
    # never catch up all the missed questions on the same tick.
    if not 0 <= min(elapsed - early, now - floor[-1].when - 9.5) - gap < 1.1:
        return None
    return Statement(intent, point.speaker), point.number
