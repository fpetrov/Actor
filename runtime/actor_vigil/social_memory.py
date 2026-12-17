"""One observer's account of offers, testimony and what others may know."""
from __future__ import annotations

from collections import Counter, deque
from copy import copy
from dataclasses import dataclass, replace
from functools import cached_property

from actor_autonomy.beliefs import Beliefs, Evidence, Incident, Mixture

from .clarification import DIRECT, SIMPLE, Draft, question
from .council_facts import near_landmark
from .dialogue import PARTINGS, Statement, interpret, normalize, vocabulary
from .events import IDENTIFIED, SIGHTS
from .neighbours import OFFERS, OPEN
from .play import BEAST, distance
from .requests import READINGS, listen
from .street import invitation
from .whereabouts import LastStop


def person(ref):
    return f"person-{ref}"


@dataclass(frozen=True, slots=True)
class Receipt:
    number: int
    day: int
    when: float
    mode: str
    speaker: int
    target: int
    note: Statement
    question: bool = False
    english: bool = False
    issued: bool = False
    restated: bool = False
    called: int = 0
    words: str = ""

    @property
    def intent(self):
        return self.note.intent

    @property
    def subject(self):
        return self.note.subject


MEMORIES = ("evidence", "mixture", "recent", "direct")


class Ledger:
    """Each verified echo or receipt is processed at most once per owner.

    Only an identified sight can override the probabilistic role estimate.
    An attribution of knowledge to another player predicts exposure, not
    whether the other player believes the claim. No remote book is inspected.
    """
    def __init__(self, watch, episode, *, memory="evidence", sightings=(), reading="requests"):
        if reading not in READINGS:
            raise ValueError("Unknown listening mode")
        self.read = listen if reading == "requests" else interpret
        book = watch.earshot
        self.me = book.self
        self.names = {p.ref: p.name for p in book.participants}
        if (memory not in MEMORIES or not 1 <= self.me <= 64 or self.me not in self.names
                or not 1 <= len(self.names) == len(book.participants) <= 8
                or not all(1 <= n <= 64 for n in self.names)):
            raise ValueError("A participating owner and a bounded roster are required")
        self.scope = (watch.stamp.round, self.me, watch.role)
        self.episode = episode
        self.memory = memory
        self.cursed = watch.role in ("werewolf", "vampire")
        self.others = tuple(sorted(n for n in self.names if n != self.me))
        self.model = None
        if not self.cursed and self.others and memory in ("evidence", "mixture"):
            # References are just slots in the protocol. Register potential
            # public witnesses without reading any NPC location or allegiance.
            fixed = tuple(person(i) for i in range(1, 65) if i not in self.names)
            cls = Mixture if memory == "mixture" else Beliefs
            self.model = cls(person(self.me), episode, tuple(map(person, self.others)), known=fixed)
        self.last = 0
        self.day = 0
        self.encounters = set()
        self.night_events = set()
        self.night_places = set()
        self.sight_places = {}
        self.treatments = set()
        # A fresh bounded Brain may recover a first-hand identification
        # after eviction. It is never a fresh local alarm or a new receipt.
        sightings = tuple(sightings)
        self.direct = {ref: kind for ref, kind in sightings if kind in IDENTIFIED
                       and 1 <= ref <= 64 and ref != self.me}
        self.cleared = {ref for ref, kind in sightings if ref in self.others and kind == "sight_clear"}
        self.current = deque(maxlen=4)
        self.turns = deque(maxlen=48)
        self.public_accounts = deque(maxlen=64)
        self.events = deque(maxlen=512)
        self.counts = Counter()
        self.estimates = {}
        self.declared = 0
        self.conflicts = set()
        self.changed_claim = set()
        self.allies = set()
        self.offers = {}
        self.assignment = ""
        self._claimed = {}
        self._alibis = set()
        self._heard_by = set()
        self._access = deque(maxlen=48)
        self._accused_by = set()
        self._defended = set()
        self._without_asides = None
        self._reset_day(watch.stamp.day)
        self._estimate()

    @cached_property
    def lexicon(self):
        # A hypothetical listener only sees typed evidence. No need to
        # build a second dictionary of utterances when modelling them.
        return vocabulary(self.names)

    def _reset_day(self, day):
        self.day = day
        self.encounters = {item for item in self.encounters if item[0] >= day - 1}
        self.night_events = {item for item in self.night_events if item[0] >= day - 1}
        self.sight_places = {key: item for key, item in self.sight_places.items() if item[0] >= day - 1}
        self.night_places = {item for item in self.night_places if item[0] >= day - 1}
        self.treatments = {item for item in self.treatments if item[0] >= day - 1}
        self.pending_offers = {}
        self.volunteered = None
        self.finished = None
        self.activity = ""
        self.stop = LastStop()
        self.order_progress = ""
        self.order_title = ""
        self.completed_title = ""
        self.stops = []
        self.group_invitation = False
        self.group_ringer = 0
        self.draft = None
        self.offers.clear()
        self.volunteers = {}
        self.sponsors = {}
        self.recovered = {}
        self.companion = 0
        self.parted = set()
        self._accused_by.clear()
        self._defended.clear()
        self.assignment = ""
        self.sent = Counter()
        self.replied = set()
        self.channels_used = Counter()
        self.last_send = -1e6
        self.last_words = None

    def _estimate(self):
        n = len(self.others)
        if self.cursed:
            self.estimates = {}
        elif self.direct:
            # A departed traveller may have been taken over by the game.
            # A verified sight can identify that resident even if this
            # Brain first opened with the reduced public directory.
            self.estimates = {p: float(p in self.direct) / len(self.direct)
                              for p in dict.fromkeys((*self.others, *self.direct))}
        elif not n:
            self.estimates = {}
        elif self.model:
            values = self.model.posterior()
            self.estimates = {p: values[person(p)] for p in self.others}
        elif self.memory == "recent":
            # Recency baseline counts the last four accusations, including
            # repeated votes of confidence. It has no model of dependence.
            weights = {p: 1 + 6 * self.current.count(p) for p in self.others}
            self.estimates = {p: w / sum(weights.values()) for p, w in weights.items()}
        else:
            self.estimates = {p: 1 / n for p in self.others}
        if self.estimates and self.cleared and not self.direct:
            # Only a verified result can remove a hypothesis. If the last
            # candidate left the room, never accuse a known innocent.
            mass = sum(v for p, v in self.estimates.items() if p not in self.cleared)
            self.estimates = {p: v / mass if mass and p not in self.cleared else 0.
                              for p, v in self.estimates.items()}

    def risk(self, ref):
        return self.estimates.get(ref, 0.)

    def trust(self, source):
        if source == self.me:
            return 1.
        if self.cursed:
            return .5
        if source in self.conflicts:
            return .08
        if self.direct:
            return .08 if source in self.direct else .90
        if self.model and 1 <= source <= 64:
            return self.model.trust(person(source))
        return .86 - .61 * self.risk(source)

    def suspect(self, minimum=.64):
        if not self.estimates:
            return 0
        best = max(self.estimates, key=self.estimates.get)
        return best if self.risk(best) >= minimum else 0

    def exposed(self, listener, statement):
        return (listener, statement.intent, statement.subject) in self._heard_by

    def shared(self, listener):
        """Subset I can place in their hearing. Never ask for their actual book."""
        if listener not in self.others:
            raise ValueError("Expected a different participant")
        return tuple(row for row, audience in self._access if listener in audience)

    def _branch_evidence(self):
        """Fork only the state mutated by _evidence and _estimate."""
        future = copy(self)
        future._without_asides = None
        future.model = self.model.branch() if self.model else None
        future.direct = self.direct.copy()
        future.cleared = self.cleared.copy()
        future._alibis = self._alibis.copy()
        future._claimed = self._claimed.copy()
        future.current = self.current.copy()
        future._accused_by = self._accused_by.copy()
        future._defended = self._defended.copy()
        future.conflicts = self.conflicts.copy()
        future.changed_claim = self.changed_claim.copy()
        return future

    def preview(self, r):
        """Evidence-only forecast. Never install a hypothetical turn or alliance."""
        future = self._branch_evidence()
        future._evidence(r)
        future._estimate()
        return future.risk(r.subject), future.suspect()

    def council_suspect(self):
        """An automatic public nomination needs the same conclusion without asides."""
        who = self.suspect()
        other = self._without_asides
        return who if other is None or other.suspect() == who else 0

    def council_conflicts(self):
        other = self._without_asides
        return self.conflicts if other is None else self.conflicts & other.conflicts

    def accusers(self, who):
        return frozenset(s for s, p in self._accused_by if p == who)

    @property
    def contested(self):
        return bool(self._accused_by)

    def witnesses(self, who):
        return frozenset(p for p, target in self._claimed.items() if target == who)

    def defended(self, who):
        return who in self._defended

    def recent(self, now, *intents, within=12., others=True):
        return next((r for r in reversed(self.turns)
                     if (not others or r.speaker != self.me) and now - r.when <= within
                     and r.day == self.day and r.intent in intents), None)

    def _evidence(self, r):
        sight = r.mode in SIGHTS
        subject = r.subject
        if r.mode == "sight_clear" and subject in self.others:
            self.cleared.add(subject)
            self.conflicts.update(self.witnesses(subject))
        elif r.mode in IDENTIFIED and 1 <= subject <= 64 and subject != self.me:
            self.direct[subject] = r.mode
            self.conflicts.update(source for source, ref in self._alibis if ref == subject)
        elif sight or r.speaker == self.me:
            return "unidentified" if sight else "echo"
        if subject not in self.names:
            return "observation" if sight else "other"
        if r.note.concern and not sight:
            self._accused_by.add((r.speaker, subject))
            if subject != self.me:
                self.current.append(subject)
        if r.intent in ("defend", "alibi"):
            self._defended.add(subject)
        if not r.note.concern and r.intent not in ("deny", "alibi") and not sight:
            return "social"
        if r.intent == "alibi":
            self._alibis.add((r.speaker, subject))
            if subject in self.direct or self._claimed.get(r.speaker) == subject:
                self.conflicts.add(r.speaker)
        if not sight and r.note.first_hand:
            old = self._claimed.setdefault(r.speaker, subject)
            # Two mutually exclusive first-person identifications cannot
            # both hold. Keep the first report but do not count the second.
            if old != subject:
                self.conflicts.add(r.speaker)
                self.changed_claim.add(r.speaker)
                return "contradiction"
            if ((subject == self.me and not self.cursed) or subject in self.cleared
                    or (r.speaker, subject) in self._alibis):
                self.conflicts.add(r.speaker)
        sign = r.intent not in ("deny", "alibi", "sight_clear")
        if not self.model:
            return "observation" if sight else "unweighted"
        source = self.me if sight else r.speaker
        kind = "observed" if sight else "claim" if r.note.first_hand or not sign else "relay"
        event = Incident(f"marked-{subject}", person(subject), .999, .001)
        shift = self.model.record(Evidence(person(self.me), self.episode, str(r.number), event,
                                           person(source), sign, kind))
        if shift.status == "contradiction" or (not sight and shift.consistency is not None
                                                and shift.consistency < .1):
            self.conflicts.add(source)
        return shift.status

    def _social(self, r, attendees):
        # I know the author heard their own words. At the fire the rules
        # guarantee public delivery, and accepted directed speech reaches
        # the named listener. Nearby bystanders are deliberately unknown.
        if r.mode in SIGHTS:
            return
        if r.mode == "council":
            listeners = set(attendees)
        else:
            listeners = {r.target} if r.target else set()
        audience = (listeners | {r.speaker}).intersection(self.others)
        for ref in audience:
            self._heard_by.add((ref, r.intent, r.subject))
        if audience and (r.note.concern or r.intent in ("deny", "alibi")):
            self._access.append((r, frozenset(audience)))
        if r.day != self.day:
            return
        if r.speaker == self.me:
            self.sent[r.intent] += 1
            self.channels_used[r.mode] += 1
            self.last_send, self.last_words = r.when, r.note
            if not self.declared and r.note.first_hand and r.subject in self.others:
                self.declared = r.subject
        if not r.target and r.mode in OPEN and r.speaker in self.others:
            if r.called and r.called != self.me:
                return
            # One open request does not bind anybody. Only a named echo
            # from this owner can turn it into this owner's commitment.
            if r.intent in OFFERS:
                self.offers.pop((r.speaker, self.me), None)
                self.pending_offers[r.speaker] = r
            elif r.intent == "part":
                self.pending_offers.pop(r.speaker, None)
                if (self.group_invitation and self.volunteered and self.volunteered.target == r.speaker
                        and self.assignment in ("stay", "meet")):
                    r = replace(r, target=self.me)
        if r.target not in self.names or r.speaker not in self.names or r.target == r.speaker:
            return
        if r.intent == "part" and r.mode in DIRECT:
            # Both parties can end this walk. A bystander can update their
            # estimate, but cannot dismiss a different pair or an unrelated job.
            for a, b in ((r.speaker, r.target), (r.target, r.speaker)):
                if self.offers.get((a, b), (None,))[0] in ("stay", "meet"):
                    del self.offers[a, b]
                if self.volunteers.get(a) in ("stay", "meet") and self.sponsors.get(a) == b:
                    del self.volunteers[a], self.sponsors[a]
                    if a == self.me and self.assignment in ("stay", "meet"):
                        self.assignment = ""
                        self.volunteered = None
                if a == self.me:
                    pending = self.pending_offers.get(b)
                    if pending and pending.intent in ("stay", "invite_meet"):
                        del self.pending_offers[b]
                    self.parted.add(b)
                    if self.companion == b:
                        self.companion = 0
            return
        # A bystander can plan around a complete exchange. They acquire
        # neither the job nor an alliance by overhearing it.
        if r.intent.startswith("invite_") or r.intent == "stay":
            job = r.intent.removeprefix("invite_")
            self.offers[r.speaker, r.target] = (job, r.when)
            if r.target == self.me:
                self.pending_offers.pop(r.speaker, None)
                if r.intent == "invite_meet" and r.mode in DIRECT:
                    self.pending_offers[r.speaker] = r
        elif r.intent.startswith("accept_") or r.intent == "along":
            job = "stay" if r.intent == "along" else r.intent.removeprefix("accept_")
            # An open question and its directed reply can both be audible to
            # a third player. Remember the volunteer without joining the pact.
            if job == "bell" and self.me not in (r.speaker, r.target):
                request = self.pending_offers.get(r.target)
                if (request and request.intent == "invite_bell" and not request.called and not request.target
                        and request.mode == r.mode and request.number < r.number
                        and 0 <= r.when - request.when <= 6):
                    self.group_ringer = r.speaker
            promise = self.offers.get((r.target, r.speaker))
            offer = self.pending_offers.get(r.target) if r.speaker == self.me else None
            if job == "meet" and (not offer or offer.number >= r.number or not r.note.place
                                  or r.note.place != offer.note.place):
                return
            if offer and offer.number < r.number:
                if (r.mode != offer.mode or OFFERS[offer.intent] != r.intent
                        or not 0 <= r.when - offer.when <= 6):
                    return
                promise = (job, offer.when)
                self.pending_offers.pop(r.target)
            if promise and promise[0] == job and 0 <= r.when - promise[1] <= 12:
                self.volunteers[r.speaker] = job
                self.sponsors[r.speaker] = r.target
                if self.me not in (r.speaker, r.target):
                    return
                other = r.target if self.me == r.speaker else r.speaker
                if other not in self.allies:
                    self.counts["agreements"] += 1
                self.allies.add(other)
                if job == "stay":
                    self.companion = other
                    self.parted.discard(other)
                elif job == "meet" and self.companion == other:
                    self.companion = 0
                if r.speaker == self.me:
                    self.finished = None
                    # A directed invitation can live only in offers. Its own
                    # accepted echo is still needed to review an active route
                    # and release the duty when the observation window ends.
                    self.volunteered = r if offer or job in ("stay", "order", "kit", "watch") else None
                    self.group_invitation = bool(offer and not offer.target)
                    self.assignment = job

    def remember(self, plan, text, now, again):
        """An unconfirmed outgoing line never counts as a receipt or agreement."""
        if plan.target in self.others and plan.voice in DIRECT and plan.statement.intent in SIMPLE:
            self.draft = Draft(self.last, self.day, now, plan.voice, plan.target, text, plan.statement, again)

    def _observe_night(self, view):
        watch = view.watch
        beast = view.person(BEAST)
        danger = (beast is not None and not (beast.wounded or beast.flying or beast.restrained)
                  and distance(watch.position, beast.at) <= 130)
        for peer in view.nearby.people:
            if peer.ref not in self.others or peer.flying or distance(watch.position, peer.at) > 80:
                continue
            if (danger or peer.wounded) and (place := near_landmark(view)):
                self.night_places.add((self.day, place))
            if danger:
                self.night_events.add((self.day, peer.ref, "beast"))
            if peer.wounded:
                self.night_events.add((self.day, peer.ref, "wound"))

    def last_night(self):
        return sorted(self.night_events, key=lambda event: (-event[0], event[2] != "wound", event[1]))

    def observe(self, v, now):
        w = v.watch
        if not w.HasField("earshot"):
            return
        b = w.earshot
        if self.scope != (w.stamp.round, b.self, w.role) or w.stamp.day < self.day:
            raise ValueError("Never share a social ledger between accounts or watches")
        if self.day != w.stamp.day:
            self._reset_day(w.stamp.day)
        self.stop.observe(v, now)
        if self.stop.place and (not self.stops or self.stops[-1] != self.stop.place):
            self.stops.append(self.stop.place)
        if v.phase == "day" and v.work.HasField("order"):
            order = v.work.order
            if order.completed_today and self.order_progress != "Поручение закончил.":
                self.order_progress = "Поручение закончил."
                self.completed_title = self.order_title
            elif order.stage and not self.order_progress:
                self.order_progress = "Успел выполнить часть поручения."
            if order.HasField("destination") and order.title:
                self.order_title = order.title
        if v.phase in ("day", "night"):
            self.encounters.update((self.day, v.phase, p.ref)
                                   for p in v.nearby.people
                                   if p.ref in self.others and "talk" in p.addressable)
        if v.phase == "night" and w.HasField("position"):
            self._observe_night(v)
        if self.draft and now - self.draft.when > 4:
            self.draft = None
        if not b.recent or b.recent[-1].number <= self.last:
            return
        attendees = {seat.person_ref for seat in v.council.seats}
        for row in b.recent:
            if row.number <= self.last:
                continue
            if row.number > self.last + 1:
                self.counts["missed"] += row.number - self.last - 1
            self.last = row.number
            issued = restated = False
            called = 0
            if row.kind in SIGHTS:
                note = Statement(row.kind, row.person)
                if (row.day == self.day and row.age <= .8 and v.phase in ("day", "night")
                        and w.HasField("position") and (place := near_landmark(v))):
                    self.sight_places[row.person, row.kind] = row.day, place
            elif row.kind in DIRECT and normalize(row.words) in PARTINGS:
                note = Statement("part")
            elif row.person == self.me and self.draft and self.draft.accepts(row, now):
                note = self.draft.note
                issued, restated = True, self.draft.again
                self.draft = None
            elif (row.kind in DIRECT and self.read is listen
                  and (turn := invitation(row.words, self.lexicon, row.target, row.person))):
                note, called = turn
            else:
                note = self.read(row.words, self.lexicon)
                if note.intent == "deny":
                    note = Statement("deny", row.person)
            r = Receipt(row.number, row.day, now - row.age, row.kind, row.person, row.target, note,
                        note.intent == "unknown" and row.target == self.me and question(row.words),
                        row.words.isascii(), issued, restated, called, row.words)
            self.turns.append(r)
            if r.mode == "council" and not r.target and (r.note.first_hand or r.intent == "defend"):
                self.public_accounts.append(r)
            self._social(r, attendees)
            self._record(r)
            self.events[-1].update(revision=w.stamp.revision, phase=v.phase)

    def _record(self, r):
        # Start the second calculation only when the first private claim
        # could affect a public accusation. Preserve the owner's full model
        # for voting, routing and trust. A truncated turn list is insufficient
        # to decide whether an old private claim tipped the balance.
        if r.mode == "aside":
            if (self._without_asides is None and not self.cursed and r.speaker != self.me
                    and (r.note.concern or r.intent in ("deny", "alibi"))):
                self._without_asides = self._branch_evidence()
        elif self._without_asides is not None:
            self._without_asides._evidence(r)
            self._without_asides._estimate()
        old, prior, trust = self.suspect(), self.risk(r.subject), self.trust(r.speaker)
        status = self._evidence(r)
        self._estimate()
        echo = r.mode not in SIGHTS and r.speaker == self.me
        bystander = bool(r.target and self.me not in (r.speaker, r.target))
        self.counts["sight" if r.mode in SIGHTS else "echo" if echo else "heard"] += 1
        self.counts["overheard"] += bystander
        self.counts["contradictions"] += status == "contradiction"
        # The private evaluator never needs raw words or names. Record
        # pre-update reliability before knowing if this report is correct.
        self.events.append({
            "number": r.number, "day": r.day, "source": r.speaker, "target": r.target,
            "voice": r.mode, "intent": r.intent, "subject": r.subject, "echo": echo,
            "overheard": bystander, "status": status, "trust_before": trust,
            "risk_before": prior, "risk_after": self.risk(r.subject),
            "suspect_before": old, "suspect_after": self.suspect(),
            "disputed": r.speaker in self.conflicts,
        })
