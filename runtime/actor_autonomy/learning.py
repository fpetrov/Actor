"""Small-data imitation and semi-Markov control over legal operations.

Replay is explicit, tabular and CPU bounded. No engine, tensor framework,
provider score or hidden game state is required for policy inference.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import math
import random
from typing import Iterable, Literal

from .port import identifier


def _check_state(key: str, legal: tuple[str, ...]):
    if type(key) is not str or not 0 < len(key) <= 256 or not key.isprintable():
        raise ValueError("State must be a compact encoded feature key")
    if type(legal) is not tuple or not 1 <= len(legal) <= 128 or len(set(legal)) != len(legal):
        raise ValueError("Actions must form a nonempty mask without duplicates")
    for action in legal:
        identifier(action)


@dataclass(frozen=True, slots=True)
class Demonstration:
    key: str
    legal: tuple[str, ...]
    action: str
    source: str

    def __post_init__(self):
        _check_state(self.key, self.legal)
        identifier(self.source)
        if self.action not in self.legal:
            raise ValueError("Illegal demonstration")


@dataclass(frozen=True, slots=True)
class Experience:
    """Attribution from measured effects, never a teacher's subjective rating.

    Outcome is the terminal utility of the participant. Progress is measured
    subgoal credit. Tick costs accrue before the end-of-interval reward.
    """
    key: str
    legal: tuple[str, ...]
    action: str
    ticks: int
    progress: float
    next_key: str = ""
    next_legal: tuple[str, ...] = ()
    status: Literal["continue", "terminated", "truncated"] = "continue"
    outcome: float | None = None

    def __post_init__(self):
        _check_state(self.key, self.legal)
        if self.action not in self.legal or type(self.ticks) is not int or not 1 <= self.ticks <= 1_000_000:
            raise ValueError("An experience requires a legal action and positive duration")
        if self.status not in ("continue", "terminated", "truncated"):
            raise ValueError("Unknown transition status")
        if self.status == "continue":
            _check_state(self.next_key, self.next_legal)
        elif self.next_key != "" or self.next_legal != ():
            raise ValueError("Do not bootstrap after an episode boundary")
        if (self.status == "terminated") != (self.outcome is not None):
            raise ValueError("Only an observed terminal result carries game utility")
        for value in (self.progress, self.outcome if self.outcome is not None else 0):
            if type(value) not in (int, float) or not -1000 <= value <= 1000:
                raise ValueError("Expected bounded finite credit")


@dataclass(frozen=True, slots=True)
class RivalTurn(Experience):
    """A public transition to a rival's move in an alternating zero-sum game.

    Rewards and progress belong to the mover. The next key and mask belong
    to its opponent. Only use this in perfect-information replay. A named
    marker prevents reloading the row as a same-owner experience by mistake.
    """
    perspective: Literal["rival"] = "rival"

    def __post_init__(self):
        Experience.__post_init__(self)
        if self.status != "continue" or self.perspective != "rival":
            raise ValueError("Rival turns require an observed opposing decision")


class Imitation:
    def __init__(self):
        self._counts: dict[str, Counter] = defaultdict(Counter)
        self.sources = Counter()

    def teach(self, demonstration: Demonstration):
        if not isinstance(demonstration, Demonstration):
            raise TypeError("Only checked demonstrations are accepted")
        self._counts[demonstration.key][demonstration.action] += 1
        self.sources[demonstration.source] += 1

    def choose(self, key: str, legal: tuple[str, ...]) -> str | None:
        _check_state(key, legal)
        counts = self._counts.get(key)
        if not counts:
            return None
        return max((a for a in legal if counts[a]), key=counts.get, default=None)

    def export(self):
        return {"counts": {k: dict(v) for k, v in self._counts.items()}, "sources": dict(self.sources)}

    @classmethod
    def restore(cls, data):
        obj = cls()
        if (type(data) is not dict or set(data) != {"counts", "sources"}
                or type(data["counts"]) is not dict or type(data["sources"]) is not dict):
            raise ValueError("Invalid demonstration table")
        for key, row in data["counts"].items():
            if type(row) is not dict:
                raise ValueError("Invalid demonstration row")
            _check_state(key, tuple(row))
            for action, count in row.items():
                obj._counts[key][action] = _count(count, positive=True)
        for source, count in data["sources"].items():
            obj.sources[identifier(source)] = _count(count, positive=True)
        if sum(obj.sources.values()) != sum(sum(v.values()) for v in obj._counts.values()):
            raise ValueError("Inconsistent source counts")
        return obj


def _count(count, *, positive=False):
    if type(count) is not int or not int(positive) <= count < 2**53:
        raise ValueError("Invalid policy count")
    return count


@dataclass(frozen=True, slots=True)
class Credit:
    gamma: float = .97
    tick_cost: float = .02
    progress_weight: float = 1.0
    outcome_weight: float = 1.0

    def __post_init__(self):
        if (any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 100
                for v in (self.gamma, self.tick_cost, self.progress_weight, self.outcome_weight))
                or not 0 < self.gamma <= 1 or self.tick_cost < 0):
            raise ValueError("Invalid discount or credit weights")

    def target(self, sample: Experience, continuation=0.0) -> float:
        if not isinstance(sample, Experience) or sample.status == "truncated":
            raise ValueError("An incomplete interval supplies no terminal return")
        discount = self.gamma ** sample.ticks
        cost = self.tick_cost * (sample.ticks if self.gamma == 1 else (1 - discount) / (1 - self.gamma))
        signal = self.progress_weight * sample.progress + self.outcome_weight * (sample.outcome or 0)
        if isinstance(sample, RivalTurn):
            continuation = -continuation
        return (self.gamma ** (sample.ticks - 1) * signal - cost
                + (discount * continuation if sample.status == "continue" else 0))


class Values:
    """Fitted tabular Q or online incremental Q. Unsupported choices abstain.

    The support mask is intentionally simple. It is not an implementation of
    CQL and makes no extrapolation guarantee on unseen features.
    """
    def __init__(self, credit=Credit(), *, min_support=1):
        if not isinstance(credit, Credit):
            raise ValueError("Expected an objective credit model")
        self.credit = credit
        self.min_support = _count(min_support, positive=True)
        self._values = {}
        self._counts = Counter()
        self.skipped = 0
        self.updates = 0

    def scores(self, key, legal):
        _check_state(key, legal)
        return {a: self._values[key, a] for a in legal
                if self._counts[key, a] >= self.min_support and (key, a) in self._values}

    def choose(self, key, legal, *, epsilon=0.0, rng: random.Random | None = None):
        scores = self.scores(key, legal)
        if not 0 <= epsilon <= 1 or epsilon and rng is None:
            raise ValueError("Exploration needs a seeded local generator and a probability")
        if epsilon and rng.random() < epsilon:
            return rng.choice(legal)
        return max(scores, key=scores.get, default=None)

    def _target(self, sample):
        future = (max(self.scores(sample.next_key, sample.next_legal).values(), default=0.0)
                  if sample.status == "continue" else 0)
        return self.credit.target(sample, future)

    def fit(self, samples: Iterable[Experience], *, passes=6):
        """Synchronous Bellman updates from a fixed dataset. Counts belong to data, not passes."""
        if type(passes) is not int or not 1 <= passes <= 64:
            raise ValueError("Invalid offline update budget")
        data = tuple(samples)
        if not all(isinstance(s, Experience) for s in data):
            raise TypeError("Only measured experiences enter replay")
        accepted = tuple(s for s in data if s.status != "truncated")
        self.skipped = len(data) - len(accepted)
        self._counts = Counter((s.key, s.action) for s in accepted)
        self._values = {}
        self.updates = 0
        for _ in range(passes):
            sums = defaultdict(float)
            for sample in accepted:
                sums[sample.key, sample.action] += self._target(sample)
            self._values = {pair: amount / self._counts[pair] for pair, amount in sums.items()}
            self.updates += len(accepted)
        return self

    def update(self, sample: Experience):
        """One online update. Only completed intervals enter the value table."""
        if not isinstance(sample, Experience):
            raise TypeError("An advice score is not a transition")
        if sample.status == "truncated":
            self.skipped += 1
            return
        target = self._target(sample)
        pair = sample.key, sample.action
        self._counts[pair] += 1
        old = self._values.get(pair, 0)
        self._values[pair] = old + self._counts[pair] ** (-.65) * (target - old)
        self.updates += 1

    def export(self):
        return {"credit": asdict(self.credit), "min_support": self.min_support,
                "skipped": self.skipped, "updates": self.updates,
                "rows": [[k, a, self._counts[k, a], v] for (k, a), v in sorted(self._values.items())]}

    @classmethod
    def restore(cls, data):
        """Rehydrate a data-only checkpoint. Never deserialize callable policies."""
        if (type(data) is not dict or set(data) != {"credit", "min_support", "skipped", "updates", "rows"}
                or type(data["rows"]) is not list or type(data["credit"]) is not dict
                or set(data["credit"]) != set(asdict(Credit()))):
            raise ValueError("Invalid value table")
        obj = cls(Credit(**data["credit"]), min_support=data["min_support"])
        obj.skipped, obj.updates = _count(data["skipped"]), _count(data["updates"])
        for row in data["rows"]:
            if type(row) is not list or len(row) != 4:
                raise ValueError("Invalid policy row")
            key, action, count, value = row
            _check_state(key, (action,))
            if ((key, action) in obj._counts or type(value) not in (float, int)
                    or not -1e20 < value < 1e20):
                raise ValueError("Duplicate or invalid policy value")
            obj._values[key, action] = value
            obj._counts[key, action] = _count(count, positive=True)
        if obj.updates < sum(obj._counts.values()):
            raise ValueError("Inconsistent replay count")
        return obj
