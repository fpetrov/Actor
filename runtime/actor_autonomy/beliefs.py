"""Private inference for a single hidden role and correlated reports.

The host adapter assigns event keys, observation quality and provenance.
Quoted players never supply any of these fields. All inference is conditional
on the evidence that reached this owner. There is no shared transcript.
"""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field
import math
from typing import Literal

from .port import _key


def probability(p):
    if type(p) not in (float, int) or not 0. < p < 1.:
        raise ValueError("Use a finite probability strictly between zero and one")


@dataclass(frozen=True, slots=True)
class Incident:
    """Prior chance of an event under the subject and all other hypotheses."""
    key: str
    subject: str
    hit: float
    false_alarm: float

    def __post_init__(self):
        _key(self.key)
        _key(self.subject)
        probability(self.hit)
        probability(self.false_alarm)


@dataclass(frozen=True, slots=True)
class Evidence:
    owner: str
    episode: str
    receipt: str
    incident: Incident
    source: str
    positive: bool
    kind: Literal["observed", "claim", "relay"]

    def __post_init__(self):
        for n in (self.owner, self.episode, self.receipt, self.source):
            _key(n)
        if (not isinstance(self.incident, Incident) or type(self.positive) is not bool
                or self.kind not in ("observed", "claim", "relay")
                or (self.source == self.owner) != (self.kind == "observed")):
            raise ValueError("Invalid provenance")


@dataclass(frozen=True, slots=True)
class Shift:
    status: str
    source_delta: float
    subject_delta: float
    consistency: float | None


@dataclass(slots=True)
class _Group:
    event: Incident
    witnesses: dict[str, bool] = field(default_factory=dict)
    direct: bool | None = None
    factors: dict[str, tuple[float, float]] = field(default_factory=dict)


class Beliefs:
    """A latent binary event per incident, marginalized over one role seat.

    An independent witness can inform both source reliability and the event.
    Declared relays are dependent and carry no new evidence. A contradictory
    restatement is flagged, without scoring either repetition as corroboration.
    """

    def __init__(self, owner: str, episode: str, candidates: tuple[str, ...], *,
                 honest=.86, deceptive=.25, known=()):
        _key(owner)
        _key(episode)
        probability(honest)
        probability(deceptive)
        if (type(candidates) is not tuple or type(known) is not tuple or not candidates
                or len(known) + len(candidates) > 64):
            raise ValueError("Use a nonempty bounded set of hypotheses")
        people = (owner, *candidates, *known)
        if len({_key(k) for k in people}) != len(people):
            raise ValueError("Each identity can have only one role in a ledger")
        self.scope = (owner, episode)
        self.people = frozenset(people)
        self.candidates = candidates
        self.honest, self.deceptive = honest, deceptive
        self._log = {h: 0. for h in candidates}
        self._events: dict[str, _Group] = {}
        self._receipts: dict[str, Evidence] = {}
        self._posterior = {h: 1 / len(candidates) for h in candidates}

    def posterior(self):
        return dict(self._posterior)

    def branch(self):
        """Independent continuation with the same owner, inputs and evidence.

        The receipt values and incident descriptions are frozen. The update
        tables, per-incident witnesses and inference caches are all private.
        """
        child = copy(self)
        child._log = self._log.copy()
        child._posterior = self._posterior.copy()
        child._receipts = self._receipts.copy()
        child._events = {k: _Group(g.event, g.witnesses.copy(), g.direct, g.factors.copy())
                         for k, g in self._events.items()}
        return child

    def log_evidence(self):
        """Log likelihood marginalized over a uniform initial role assignment."""
        peak = max(self._log.values())
        mass = sum(math.exp(z - peak) for z in self._log.values())
        return peak + math.log(mass / len(self._log))

    def trust(self, source):
        """Probability of a faithful next report, before seeing its contents."""
        if source not in self.people or source == self.scope[0]:
            raise ValueError("Unknown source")
        p = self._posterior.get(source, 0.)
        return p * self.deceptive + (1 - p) * self.honest

    def event(self, key):
        """Posterior over the event itself. A direct observation fixes this bit."""
        g = self._events[key]
        if g.direct is not None:
            return float(g.direct)
        return sum(p * g.factors[h][1] for h, p in self._posterior.items())

    def _update(self, g):
        # Conditional independence holds between distinct events only.
        # A direct observation fixes the event but need not prove the role.
        for h in self.candidates:
            chance = g.event.hit if g.event.subject == h else g.event.false_alarm
            yes, no = math.log(chance), math.log1p(-chance)
            for witness, sign in g.witnesses.items():
                accuracy = self.deceptive if h == witness else self.honest
                match, flip = math.log(accuracy), math.log1p(-accuracy)
                yes += match if sign else flip
                no += flip if sign else match
            if g.direct is None:
                log = max(yes, no) + math.log1p(math.exp(-abs(yes - no)))
                posterior = math.exp(yes - log)
            else:
                log = yes if g.direct else no
                posterior = float(g.direct)
            self._log[h] += log - g.factors.get(h, (0., 0.))[0]
            g.factors[h] = (log, posterior)
        base = max(self._log.values())
        w = {h: math.exp(z - base) for h, z in self._log.items()}
        total = sum(w.values())
        self._posterior = {h: v / total for h, v in w.items()}

    def record(self, row: Evidence):
        if not isinstance(row, Evidence) or (row.owner, row.episode) != self.scope:
            raise ValueError("Wrong evidence owner or episode")
        e = row.incident
        if row.source not in self.people or e.subject not in self.people:
            raise ValueError("Unknown participant")
        if row.receipt in self._receipts:
            if self._receipts[row.receipt] != row:
                raise ValueError("Changed receipt")
            return Shift("duplicate", 0., 0., None)
        if len(self._receipts) >= 1024:
            return Shift("full", 0., 0., None)
        g = self._events.get(e.key)
        if g is not None and g.event != e:
            raise ValueError("Inconsistent incident identity")
        if g is None and len(self._events) >= 256:
            return Shift("full", 0., 0., None)
        self._receipts[row.receipt] = row
        if row.kind == "relay":
            return Shift("relay", 0., 0., None)
        if g is None:
            g = self._events[e.key] = _Group(e)
        previous = g.direct if row.kind == "observed" else g.witnesses.get(row.source)
        if previous is not None:
            return Shift("repeated" if previous == row.positive else "contradiction", 0., 0., None)
        if row.kind == "observed":
            g.direct = row.positive
        else:
            g.witnesses[row.source] = row.positive
        before = self._posterior
        self._update(g)
        p = self.event(e.key)
        def delta(k):
            return self._posterior.get(k, 0.) - before.get(k, 0.)
        return Shift("applied", delta(row.source), delta(e.subject), p if row.positive else 1 - p)


class Mixture:
    """Co-infer the hidden seat and a game-long reporting tendency on a finite grid."""

    def __init__(self, owner, episode, candidates, *, known=(), honest=.86, tendencies=(.25, .55, .80)):
        if (type(tendencies) is not tuple or not 1 <= len(tendencies) <= 8
                or len(set(tendencies)) != len(tendencies)):
            raise ValueError("Expected 1–8 distinct fidelity hypotheses")
        self._models = tuple(Beliefs(owner, episode, candidates, known=known, honest=honest, deceptive=p)
                             for p in tendencies)
        self._weights = (1 / len(tendencies),) * len(tendencies)
        self._posterior = self._models[0].posterior()

    def _mix(self, measure):
        return sum(w * measure(m) for w, m in zip(self._weights, self._models, strict=True))

    def branch(self):
        """Keep the current mixture weights and branch every conditional model."""
        child = copy(self)
        child._models = tuple(m.branch() for m in self._models)
        child._posterior = self._posterior.copy()
        return child

    def posterior(self):
        return dict(self._posterior)

    def tendencies(self):
        return {m.deceptive: w for w, m in zip(self._weights, self._models, strict=True)}

    def trust(self, source):
        return self._mix(lambda m: m.trust(source))

    def event(self, key):
        return self._mix(lambda m: m.event(key))

    def record(self, row):
        updates = [m.record(row) for m in self._models]
        if updates[0].status != "applied":
            return updates[0]
        evidence = [m.log_evidence() for m in self._models]
        best = max(evidence)
        relative = [math.exp(v - best) for v in evidence]
        total = sum(relative)
        self._weights = tuple(r / total for r in relative)
        before = self._posterior
        self._posterior = {h: self._mix(lambda m: m._posterior[h]) for h in before}
        p = self.event(row.incident.key)
        def delta(k):
            return self._posterior.get(k, 0.) - before.get(k, 0.)
        return Shift("applied", delta(row.source), delta(row.incident.subject), p if row.positive else 1 - p)
