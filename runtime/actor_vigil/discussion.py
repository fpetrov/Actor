"""Take turns on the common floor using only this participant's public history."""
from __future__ import annotations

from collections import Counter

from .dialogue import Statement


INVITATIONS = frozenset(("open_floor", "room_opinion", "break_silence"))
REPLIES = frozenset(("compare", "uncertain", "listening", "check_account"))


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
    base = {"open_floor": 1.06, "room_opinion": 1.49, "break_silence": 1.24}[prompt.intent]
    pause = base + .12 * (roster.index(book.me) % 3) + .38 * min(spoken[book.me], 2)
    if now - prompt.when < pause + 1.55 * rank:
        return None
    mine = {r.intent for r in floor if r.speaker == book.me}
    if len(mine & REPLIES) >= 2 or any(
            r.intent in REPLIES and 0 <= now - r.when < 5 for r in floor):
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
