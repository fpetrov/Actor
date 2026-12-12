"""Resolve one listener's outstanding requests using only visible changes and receipts."""
from __future__ import annotations

from actor_runtime.skills import SkillError

from .dialogue import normalize, SPOKEN, WITHDRAWALS, vocabulary
from .requests import listen


LIFETIME = 13.
STREET = ("talk", "aside", "whisper", "call")
RELIEF = frozenset(map(normalize, SPOKEN["relieved"] + WITHDRAWALS))


def current(book, now):
    """A disavowal only concerns the speaker's own earlier personal alarm."""
    closed = set()
    for r in reversed(book.turns):
        if (r.day != book.day or r.mode not in STREET or r.speaker not in book.others
                or not 0 <= now - r.when <= LIFETIME):
            continue
        if r.intent == "relieved":
            closed.add(r.speaker)
        elif r.note.request:
            if r.intent == "alarm" and (r.speaker in closed or r.number <= book.recovered.get(r.speaker, 0)):
                continue
            if book.trust(r.speaker) >= .45:
                return r


def response(book, started, now):
    """A helper acknowledged my own recent cry on a channel I heard."""
    for r in reversed(book.turns):
        if (r.day != book.day or r.number <= started or r.mode not in STREET or not 0 <= now - r.when <= 8):
            continue
        if r.speaker == book.me and r.intent == "relieved":
            return None
        if r.intent == "respond" and r.speaker in book.others and r.target == book.me:
            if any(q.day == book.day and started < q.number < r.number and q.mode == "call"
                   and q.speaker == book.me and q.intent == "alarm" and 0 <= now - q.when <= LIFETIME
                   for q in book.turns):
                return r


class Approach:
    """Guard for installed navigate Skills, including non-Director clients.

    A receipt can shorten a walk. It cannot choose a location, spend a kit,
    declare that a patient recovered or suppress a visible rescue.
    """
    def __init__(self, start, number, clock):
        w = start.watch
        row = next((r for r in w.earshot.recent if r.number == number), None)
        if (not row or row.day != w.stamp.day or row.kind not in STREET or row.person == w.earshot.self
                or row.person not in {p.ref for p in w.earshot.participants} or not 0 <= row.age <= LIFETIME):
            raise SkillError("appeal_missing", "Expected a fresh local request heard by this traveller")
        note = listen(row.words, vocabulary({}))
        if not note.request:
            raise SkillError("appeal_missing", "This receipt is not a request for aid")
        self.clock, self.until = clock, clock() + LIFETIME - row.age
        self.scope = (w.stamp.round, w.stamp.day, w.earshot.self)
        self.number = number
        self.caller = row.person if note.intent == "alarm" else 0

    def __call__(self, view):
        w = view.watch
        if (self.scope != (w.stamp.round, w.stamp.day, w.earshot.self) or self.clock() > self.until
                or any(p.wounded and not p.flying for p in view.nearby.people)):
            return False
        if self.caller:
            for r in reversed(w.earshot.recent):
                if r.number <= self.number:
                    break
                if (r.kind in STREET and r.person == self.caller and r.day == w.stamp.day
                        and normalize(r.words) in RELIEF):
                    return False
        return True
