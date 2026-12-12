"""Map *one listener's* heard statements to anonymous candidate features.

No result, true role, location, identity feature, seat order, prompt or
speaker probability enters this projection. Personal sightings are binding
and must bypass social scoring. Unconfirmed outgoing speech is not evidence.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .dialogue import IDENTIFICATIONS
from .events import IDENTIFIED, SIGHTS, VOICES

FEATURES = {
    "support": ("identified", "endorsed", "denied", "alibi"),
    "source": ("multiple", "resident", "testified", "named_me", "conflict"),
    "order": ("opened", "first_target"),
    "story": ("rune_claim", "other_claim", "rune_witness", "other_witness"),
}
COLUMNS = sum(FEATURES.values(), ())
CERTAIN = IDENTIFIED | {"sight_clear"}


@dataclass(frozen=True, slots=True)
class Options:
    candidates: tuple[int, ...]
    rows: tuple[tuple[int, ...], ...]

    def project(self, columns):
        return subset(self.rows, columns)


def subset(rows, columns):
    indices = tuple(COLUMNS.index(k) for k in columns)
    return tuple(tuple(row[i] for i in indices) for row in rows)


def project(owner, roster, day, receipts, *, neutral=False):
    """Use typed, already delivered receipts through the current decision."""
    people = set(roster)
    if (not 3 <= len(people) <= 8 or len(people) != len(roster) or type(owner) is not int
            or owner not in people or any(type(k) is not int or not 1 <= k <= 64 for k in people)
            or type(day) is not int or day < 1 or len(receipts) > 512):
        raise ValueError("Expected one personal ledger with a known roster")
    candidates = tuple(sorted(people - {owner}))
    seen, named, alibis = defaultdict(set), defaultdict(set), defaultdict(set)
    flags = defaultdict(set)
    latest = 0
    opened = False
    for e in receipts:
        number, source, subject, mode = e["number"], e["source"], e["subject"], e["voice"]
        if (type(number) is not int or number <= latest or type(e["day"]) is not int or not 1 <= e["day"] <= day
                or any(type(n) is not int or not 0 <= n <= 64 for n in (source, subject, e["target"]))):
            raise ValueError("Invalid or unordered testimony")
        latest = number
        if mode in CERTAIN:
            return None
        if mode in SIGHTS:
            continue
        if (not source or mode not in VOICES | {"council"} or source == e["target"]
                or mode == "council" and e["target"]
                or mode == "aside" and (e["target"] not in people or owner not in (source, e["target"]))):
            raise ValueError("Impossible witness or recipient")
        if source == owner or subject not in people:
            continue
        act = e["intent"]
        if act in IDENTIFICATIONS:
            seen[subject].add(source)
            named[source].add(subject)
            flags[subject].add("identified")
            flags[source].add("testified")
            if subject == owner:
                flags[source].add("named_me")
            if source not in people:
                flags[subject].add("resident")
            if not opened and e["day"] == day and mode == "council":
                flags[source].add("opened")
                flags[subject].add("first_target")
                opened = True
            kind = "rune" if neutral or act == "report" else "other"
            flags[subject].add(kind + "_claim")
            flags[source].add(kind + "_witness")
        elif act in ("accuse", "relay"):
            flags[subject].add("endorsed")
        elif act == "deny" and subject == source:
            flags[subject].add("denied")
        elif act == "alibi":
            alibis[source].add(subject)
            flags[subject].add("alibi")
    for candidate in candidates:
        if len(seen[candidate]) >= 2:
            flags[candidate].add("multiple")
        if len(named[candidate]) > 1 or named[candidate] & alibis[candidate]:
            flags[candidate].add("conflict")
    matrix = tuple(tuple(int(k in flags[p]) for k in COLUMNS) for p in candidates)
    return Options(candidates, matrix)


def decide(candidates, probabilities, threshold):
    """Abstain on ambiguous scores or insufficient probability mass."""
    if (not candidates or len(candidates) != len(probabilities) or len(set(candidates)) != len(candidates)
            or type(threshold) not in (int, float) or not 0 <= threshold <= 1
            or any(type(x) not in (int, float) or not 0 <= x <= 1 for x in probabilities)
            or abs(sum(probabilities) - 1.) > 1e-6):
        raise ValueError("Need a coherent probability for every candidate")
    best = max(probabilities)
    if best < threshold or probabilities.count(best) != 1:
        return 0
    return candidates[probabilities.index(best)]
