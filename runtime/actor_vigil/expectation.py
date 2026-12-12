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


def outlook(view):
    """Bounded snapshot for an agent without a long-lived Ledger."""
    w = view.watch
    card = dict(revision=w.stamp.revision, phase=view.phase, predictions=[],
                rules="Estimates from your own receipts only. Assume a civilian using evidence memory. "
                      "Shared uses common statements. Declared also considers the speaker's own first-person claim. "
                      "Predicted targets are participant refs, not seat numbers. Zero means abstention. A claim can be false. "
                      "A speaker can abstain or change their mind. No roles or ballots are revealed.")
    if view.phase not in ("day", "ringing", "discussion") or w.stamp.day < 1:
        return dict(card, status="outside_forecast_window")
    if not w.HasField("earshot") or not w.earshot.self:
        return dict(card, status="missing_directory")
    # Missing early messages could conceal a contradictory statement.
    if any(row.number != i for i, row in enumerate(w.earshot.recent, 1)):
        return dict(card, status="incomplete_history")
    book = Ledger(w, "outlook")
    book.observe(view, 0.)
    for peer in book.others:
        common = book.shared(peer)
        if not common:
            continue
        guess = anticipate(book, peer)
        card["predictions"].append(dict(person=peer, receipts=len(common), shared=guess.shared,
                                        declared=guess.declared, claim=guess.claim or None))
    return dict(card, status="estimated" if card["predictions"] else "no_common_evidence")
