"""Optional first-council advice for a civilian choosing the white stone."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from actor_autonomy import conditional
from . import claims, corroboration

MINIMUM = 5
THRESHOLD = .64
COLUMNS = corroboration.COLUMNS


def packet(model, examples):
    """Retain only anonymous binary options, fitted weights and their frequencies."""
    result = {"model": model.export(), "examples": [
        [["".join(map(str, row)) for row in item.rows], item.label, item.count]
        for item in conditional.pool(examples)]}
    restore(result)
    return result


def restore(data):
    if (type(data) is not dict or data.keys() != {"model", "examples"}
            or type(data["examples"]) is not list or not 1 <= len(data["examples"]) <= 512):
        raise ValueError("Expected bounded anonymous testimony")
    model = conditional.Model.restore(data["model"])
    if model.columns != COLUMNS:
        raise ValueError("Wrong testimony features")
    rows = []
    for item in data["examples"]:
        if (type(item) is not list or len(item) != 3 or type(item[0]) is not list or len(item[0]) != 3
                or any(type(key) is not str or len(key) != len(COLUMNS) or set(key) - {"0", "1"}
                       for key in item[0])):
            raise ValueError("Expected three anonymous candidate rows")
        keys, label, count = item
        rows.append(conditional.Observation(tuple(tuple(map(int, k)) for k in keys), label, count))
    if tuple(rows) != conditional.pool(rows):
        raise ValueError("Table must be canonical and pooled")
    return corroboration.Policies(model, conditional.Consensus(COLUMNS, rows, minimum=MINIMUM), THRESHOLD, .9)


@dataclass(frozen=True, slots=True)
class Advice:
    status: str
    table: int = 0
    agreed: int = 0


def suggest(policies, owner, roster, events):
    """Candidate handles belong to this observer. Neither seats nor the outcome are features."""
    if (len(roster) != 4 or len(events) > 512
            or any(e["number"] != i or e["day"] != 1 for i, e in enumerate(events, 1))):
        return Advice("incomplete")
    options = claims.project(owner, roster, 1, events)
    if options is None:
        return Advice("direct")
    proposals, status = policies.compare(options.project(COLUMNS), None)
    if proposals["unanimous"] is None:
        return Advice(status)
    candidate = options.candidates[proposals["unanimous"]]
    if proposals["guarded"] is None:
        return Advice("disagree", candidate)
    return Advice("supported", candidate, candidate)


class Selector:
    """One instance per traveller. Never revises the ledger or selects speech."""

    def __init__(self, policies, *, apply=True):
        if type(apply) is not bool:
            raise ValueError("Explicitly enable a supplement or just observe")
        self.policies, self.apply = policies, apply
        self.sources = Counter()
        self.recent: dict[int, Advice] = {}

    def __call__(self, frame, choice):
        return None

    def vote(self, book, seats, default, revision):
        if (default or book.cursed or book.memory != "evidence" or book.day != 1
                or book.direct or book.cleared or book.suspect() or len(book.names) != 4
                or book.me in seats or not set(book.others) <= seats.keys()
                or book.counts["missed"] or book.last != len(book.events)):
            return default
        advice = suggest(self.policies, book.me, book.names, book.events)
        # Count distinct watches, not polls of the same ballot. Confirmations
        # are recorded only by the Skill and the official verdict.
        self.sources["witness_considered"] = 1
        if advice.agreed:
            self.sources["witness_suggested"] = 1
        self.recent[revision] = advice
        if len(self.recent) > 64:
            del self.recent[next(iter(self.recent))]
        return advice.agreed if self.apply else default
