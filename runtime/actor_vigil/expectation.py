"""A traveller may predict another's choice without accepting their story as evidence."""
from __future__ import annotations

from dataclasses import dataclass

from . import audience
from .social_memory import Ledger


@dataclass(frozen=True, slots=True)
class Intention:
    """Zero means abstention for estimates and no usable statement for a claim."""
    shared: int
    claim: int
    concern: int

    @property
    def declared(self) -> int:
        return self.claim or self.shared

    @property
    def broad(self) -> int:
        return self.concern or self.shared


def estimate(roster, listener, shared, memory, day: int) -> Intention:
    """Read the listener's own statements as a possible commitment, never a sight."""
    if listener not in roster or len(roster) < 2 or type(day) is not int or day < 1:
        raise ValueError("Require a known participant and an active day")
    public = tuple(shared)
    baseline = audience.listener_model(roster, listener, public, memory)
    claims, concerns, cleared = set(), set(), set()
    for r in public:
        if r.day > day:
            raise ValueError("Cannot use a future conversation")
        if r.day != day or r.speaker != listener:
            continue
        if r.note.first_hand:
            claims.add(r.subject)
        if r.note.concern:
            concerns.add(r.subject)
        if r.intent == "alibi":
            cleared.add(r.subject)

    def consistent(choices):
        if len(choices) == 1:
            ref, = choices
            if ref in roster and ref != listener and ref not in cleared:
                return ref
        return 0

    return Intention(baseline.suspect(), consistent(claims), consistent(concerns))


def anticipate(book: Ledger, listener: int) -> Intention:
    """Use only receipts this owner can attribute to the chosen listener."""
    return estimate(book.names, listener, book.shared(listener), book.memory, book.day)
