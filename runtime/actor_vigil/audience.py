"""Choose a plausible recipient from one traveller's partial information.

A private question at arm's length and a statement in the square have
different audiences. Only the server decides who actually heard the reply.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from . import pb
from .dialogue import Statement
from .events import VOICES
from .play import distance
from .social_memory import Ledger, Receipt


@dataclass(frozen=True, slots=True)
class Forecast:
    before: float
    after: float
    new_support: bool

    @property
    def gain(self):
        # A switch over the suspicion threshold outranks mere reinforcement.
        return max(0., self.after - self.before) + int(self.new_support)


@dataclass(frozen=True, slots=True)
class Delivery:
    listener: int
    mode: str
    subject: int
    gain: float


def forecast(roster, listener, receipts, memory, author, subject):
    """Simulate one additional first-hand report to a hypothetical civilian.

    Deliberately no argument for a target account, identity of the real
    adversary, private observation or future ballot. This is a prediction
    under the sender's memory rule. The listener can disagree.
    """
    base = listener_model(roster, listener, receipts, memory)
    return predict(base, author, subject)


def listener_model(roster, listener, receipts, memory):
    watch = pb.WatchObservation(role="villager", stamp={"round": 1, "day": 1},
        earshot={"self": listener, "participants": [{"ref": r, "name": str(r)} for r in sorted(roster)]})
    hypothesis = Ledger(watch, "forecast", memory=memory)
    last = 0
    for r in receipts:
        if (r.mode != "council" and (r.mode not in VOICES or listener not in (r.speaker, r.target))
                or r.number <= last or r.day < hypothesis.day):
            raise ValueError("Not an ordered stream of shared statements")
        if r.day != hypothesis.day:
            hypothesis._reset_day(r.day)
        # Filtered accounts carry the sender's ordering. Never pull in
        # missing receipts or synthetic witnesses to fill these gaps.
        hypothesis._evidence(r)
        last = r.number
    hypothesis.last = last
    hypothesis._estimate()
    return hypothesis


def predict(hypothesis, author, subject):
    if author == subject or author not in hypothesis.others or subject not in hypothesis.others:
        raise ValueError("A claim needs three different known participants")
    before = hypothesis.risk(subject)
    informed = hypothesis.suspect() == subject
    after, choice = hypothesis.preview(Receipt(hypothesis.last + 1, hypothesis.day, 0., "talk",
                                               author, hypothesis.me, Statement("report", subject)))
    return Forecast(before, after, not informed and choice == subject)


class Audience:
    """Bounded first-order listener models, invalidated on each new receipt."""

    def __init__(self, book):
        self.book = book
        self.near_collection = set()
        self.runes = None
        self.previous = frozenset()
        self._revision = None
        self._forecasts = {}
        self._models = {}
        self.metrics = Counter()

    def watch(self, v):
        # A marked traveller can notice who was standing nearby around
        # collection time. Distance does not establish a witness's sight.
        if not self.book.cursed or v.phase != "day":
            return
        now = frozenset(p.ref for p in v.nearby.people if p.ref in self.book.others
                        and distance(v.watch.position, p.at) <= 100)
        if self.runes is not None and v.watch.runes > self.runes:
            self.near_collection.update(now | self.previous)
        self.previous = now
        self.runes = v.watch.runes

    def gain(self, listener, subject):
        b = self.book
        revision = b.day, b.last
        if revision != self._revision:
            self._revision, self._forecasts, self._models = revision, {}, {}
        key = listener, subject
        if key not in self._forecasts:
            shared = b.shared(listener)
            # Someone who already claims to have seen it needs no
            # introduction. Giving it more weight would count it twice.
            if any(r.note.first_hand and r.subject == subject and r.speaker in (b.me, listener)
                   for r in shared):
                self._forecasts[key] = 0.
            else:
                if listener not in self._models:
                    self._models[listener] = listener_model(b.names, listener, shared, b.memory)
                    self.metrics["replays"] += 1
                prediction = predict(self._models[listener], b.me, subject)
                self.metrics["forecasts"] += 1
                self._forecasts[key] = prediction.gain
        return self._forecasts[key]

    def delivery(self, nearby, candidates, subject, *, requested=0, modes=("aside", "whisper", "talk"),
                 danger=False):
        """Choose whom to address and the quietest mode with the greatest useful reach."""
        b = self.book
        valid = [p for p in candidates if p in b.others and p in nearby and p != subject
                 and not nearby[p].wounded and b.trust(p) >= .45]
        options = []
        for i, mode in enumerate(modes):
            if mode != "aside" and (danger or subject in nearby and mode in nearby[subject].addressable):
                continue
            reachable = [p for p in valid if mode in nearby[p].addressable]
            for listener in reachable:
                if requested and listener != requested:
                    continue
                weight = self.gain(listener, subject)
                if weight <= 0:
                    continue
                # The named addressee is the best prediction. A bystander
                # can leave between this observation and delivery.
                bonus = 0. if mode == "aside" else .5 * sum(
                    self.gain(p, subject) for p in reachable if p != listener)
                value = weight + bonus
                key = (value, -i, listener in b.allies, b.trust(listener), -listener)
                options.append((key, Delivery(listener, mode, subject, value)))
        return max(options, key=lambda pair: pair[0])[1] if options else None

    def prospects(self, local):
        b = self.book
        # Never recruit a possible witness to the same incident, a known
        # accuser or a partner who has already identified somebody else.
        return [r for r in local if r not in self.near_collection and r not in b.accusers(b.me)
                and not any(e.note.first_hand and e.speaker == r for e in b.shared(r))]

    def private_bluff(self, nearby, local):
        b = self.book
        if not b.cursed or len(b.others) < 2:
            return None
        candidates = self.prospects(local)
        options = []
        for target in b.others:
            if target in b.allies:
                continue
            proposal = self.delivery(nearby, candidates, target, modes=("aside", "whisper"))
            if proposal:
                options.append(proposal)
        return max(options, key=lambda p: (p.subject not in nearby, p.gain, -p.subject), default=None)

    def best_cover(self, seated, pressed):
        b = self.book
        if not b.cursed or not seated or not set(seated) <= set(b.others):
            raise ValueError("Only a marked participant can select a cover")
        def rank(subject):
            support = sum(self.gain(other, subject) for other in seated
                          if other != subject and other not in pressed and other not in self.near_collection)
            return subject not in b.allies, support, subject in pressed, -subject
        return max(seated, key=rank)
