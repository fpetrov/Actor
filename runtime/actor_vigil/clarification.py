"""A short, private exchange to recover a missed request.

The initiator keeps only its own outstanding question, and can repeat it
only after a matching server echo and a direct request from the same peer.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from .dialogue import Statement
from .handbook import LOCAL_LETTERS, VOICE_RANGE


MODES = ("off", "passing", "pause")
DIRECT = ("aside", "whisper", "talk")
# A restatement can never imply first-hand knowledge, accuse someone, or
# consent to a commitment. Give one specific task instead of a preamble.
SIMPLE = {
    "invite_kit": ("Сходишь за повязкой?", "Can you bring a bandage?"),
    "invite_watch": ("Присмотришь за рунами?", "Can you watch the runes?"),
    "invite_bell": ("Созовёшь сход?", "Can you ring the bell?"),
    "ask": ("Кто взял руну?", "Who took the rune?"),
    "stay": ("Идём вместе?", "Let's stick together?"),
}


def question(text):
    text = text.strip()
    return (4 <= len(text) <= LOCAL_LETTERS and text.endswith("?") and text.count("?") == 1
            and any(c.isalpha() for c in text)
            and all(c.isalpha() or c in " ,'.!?—–-" for c in text))


@dataclass(frozen=True, slots=True)
class Draft:
    after: int
    day: int
    when: float
    mode: str
    target: int
    text: str
    note: Statement
    again: bool

    def accepts(self, row, now):
        return (row.number > self.after and row.day == self.day and now - self.when <= 4
                and row.age <= now - self.when + .5 and row.target == self.target
                and row.kind == self.mode and row.words == self.text)


def previous(book, request, now):
    """The last words between the two participants must be the original question."""
    for r in reversed(book.turns):
        if r.number >= request.number:
            continue
        if (r.speaker, r.target) == (request.speaker, book.me):
            return None
        if r.speaker == book.me and r.target == request.speaker:
            if (r.day == book.day and r.issued and not r.restated and r.mode in DIRECT
                    and r.intent in SIMPLE and 0 <= now - r.when <= 7):
                return r
            return None
    return None


def proposal(book, row, nearby, now):
    if (row.day != book.day or row.target != book.me or row.speaker not in nearby
            or row.mode not in DIRECT or row.number in book.replied or not 0 <= now - row.when <= 5):
        return None
    for later in reversed(book.turns):
        if later.number <= row.number:
            break
        if ((later.speaker == row.speaker and later.target == book.me)
                or (later.speaker == book.me and later.target == row.speaker)):
            return None
    ceiling = DIRECT.index(row.mode)
    if row.intent == "unknown" and row.question and not book.sent["repeat"]:
        topic, intent = "request_repeat", "repeat"
    elif row.intent == "repeat":
        original = previous(book, row, now)
        if not original:
            return None
        ceiling = min(ceiling, DIRECT.index(original.mode))
        topic, intent = "restate", original.intent
    else:
        return None
    # Stay on the same channel if possible, or use a narrower one.
    voice = next((v for v in reversed(DIRECT[:ceiling + 1]) if v in nearby[row.speaker].addressable), "")
    return (topic, intent, voice) if voice else None


def waiting(book, v, now):
    """Briefly preserve contact during a repair. Don't chase anyone to finish it."""
    for r in reversed(book.turns):
        if r.day != book.day or now - r.when > 4 or r.mode not in DIRECT:
            continue
        if r.speaker == book.me and r.target:
            # Time for a response or a 2.5s cooldown on the other person's side.
            if r.intent == "repeat":
                limit = 3.4
            elif r.issued and r.intent in SIMPLE:
                limit = .85
            else:
                return False
            peer = v.person(r.target)
        elif r.target == book.me:
            peer = v.person(r.speaker)
            if r.intent == "repeat" and previous(book, r, now):
                limit = 3.2
            elif r.intent in SIMPLE and any(
                    p.intent == "repeat" and p.speaker == book.me and p.target == r.speaker
                    and p.day == book.day and p.number < r.number and now - p.when <= 4 for p in book.turns):
                # The listener may still be finishing its own cooldown.
                limit = .85
            else:
                return False
        else:
            continue
        if not peer or peer.wounded or not 0 <= now - r.when < limit:
            return False
        if v.watch.earshot.cooldown > 0:
            # The guest omits all addressable modes while speech is cooling
            # down. Geometry remains the server's decision on the next send.
            # Distance only bounds a brief wait for a visible neighbour.
            here = v.watch.position
            return math.hypot(here.x - peer.at.x, here.y - peer.at.y) <= VOICE_RANGE[r.mode]
        return r.mode in peer.addressable
    return False
