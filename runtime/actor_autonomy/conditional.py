"""Small conditional logit models over a varying set of eligible candidates.

The environment supplies one binary row per option. Reuse one coefficient
vector for every row. No permanent identity, seat or action index is learned.
Training takes validated labels and has no access to the live environment.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
import math

from .port import identifier


Rows = tuple[tuple[int, ...], ...]


def _features(rows, width=None):
    if type(rows) is not tuple or not 2 <= len(rows) <= 32 or type(rows[0]) is not tuple:
        raise ValueError("Expected between 2 and 32 candidate rows")
    size = len(rows[0])
    if not 1 <= size <= 64 or width is not None and size != width:
        raise ValueError("Invalid number of features")
    if any(type(row) is not tuple or len(row) != size or
           any(type(v) is not int or v not in (0, 1) for v in row) for row in rows):
        raise ValueError("Expected an immutable rectangular binary matrix")


def _names(columns):
    if (type(columns) is not tuple or not 1 <= len(columns) <= 64
            or len({identifier(name) for name in columns}) != len(columns)):
        raise ValueError("Expected unique feature names")


@dataclass(frozen=True, slots=True)
class Observation:
    rows: Rows
    label: int
    count: int = 1

    def __post_init__(self):
        _features(self.rows)
        if (type(self.label) is not int or not 0 <= self.label < len(self.rows)
                or type(self.count) is not int or not 1 <= self.count <= 1_000_000):
            raise ValueError("Invalid candidate label or frequency")


def pool(examples: Iterable[Observation]) -> tuple[Observation, ...]:
    """Drop option order and combine equivalent examples without changing their loss."""
    counts = Counter()
    total = 0
    for i, item in enumerate(examples):
        if type(item) is not Observation or i >= 8192:
            raise ValueError("Supply up to 8192 validated observations")
        total += item.count
        if total > 1_000_000:
            raise ValueError("Observation weight limit exceeded")
        rows = tuple(sorted(item.rows))
        # Candidates with identical features have equal log likelihood and gradient.
        counts[rows, rows.index(item.rows[item.label])] += item.count
    return tuple(Observation(rows, label, count) for (rows, label), count in sorted(counts.items()))


def _distribution(weights, active):
    scores = [math.fsum(weights[i] for i in row) for row in active]
    offset = max(scores)
    raw = [math.exp(score - offset) for score in scores]
    total = math.fsum(raw)
    return tuple(x / total for x in raw)


def _active(rows):
    return tuple(tuple(i for i, present in enumerate(row) if present) for row in rows)


@dataclass(frozen=True, slots=True)
class Model:
    columns: tuple[str, ...]
    weights: tuple[float, ...]

    def __post_init__(self):
        _names(self.columns)
        if (type(self.weights) is not tuple or len(self.weights) != len(self.columns)
                or any(type(w) not in (int, float) or not -100 <= w <= 100 for w in self.weights)):
            raise ValueError("Invalid coefficient vector")

    def probabilities(self, rows: Rows) -> tuple[float, ...]:
        _features(rows, len(self.columns))
        return _distribution(self.weights, _active(rows))

    def export(self):
        return {"spec": "actor.logit.v1", "columns": list(self.columns), "weights": list(self.weights)}

    @classmethod
    def restore(cls, data):
        if (type(data) is not dict or data.keys() != {"spec", "columns", "weights"}
                or data["spec"] != "actor.logit.v1" or type(data["columns"]) is not list
                or type(data["weights"]) is not list):
            raise ValueError("Invalid conditional logit checkpoint")
        return cls(tuple(data["columns"]), tuple(data["weights"]))


def fit(columns: tuple[str, ...], examples: Iterable[Observation], *, l2=.02, iterations=320):
    """Deterministic gradient descent on mean negative log likelihood plus l2/2 ||w||²."""
    _names(columns)
    if (type(l2) not in (int, float) or not .001 <= l2 <= 10
            or type(iterations) is not int or not 1 <= iterations <= 4096):
        raise ValueError("Invalid penalty or iteration budget")
    data = pool(examples)
    if not data or any(len(item.rows[0]) != len(columns) for item in data):
        raise ValueError("Need labelled rows with the declared schema")
    if iterations * len(columns) * sum(len(item.rows) for item in data) > 100_000_000:
        raise ValueError("Training work limit exceeded")
    total = sum(item.count for item in data)
    prepared = [(_active(item.rows), item.label, item.count / total) for item in data]
    weights = [0.] * len(columns)
    # The likelihood Hessian is a mean covariance matrix. Its spectral norm
    # is bounded by its trace. Each binary column contributes at most 1/4.
    rate = 1 / (.25 * len(columns) + l2)
    for _ in range(iterations):
        grad = [l2 * x for x in weights]
        for rows, label, frequency in prepared:
            probabilities = _distribution(weights, rows)
            for j, active in enumerate(rows):
                delta = (probabilities[j] - int(j == label)) * frequency
                for i in active:
                    grad[i] += delta
        weights = [w - rate * step for w, step in zip(weights, grad, strict=True)]
    return Model(columns, tuple(weights))

@dataclass(frozen=True, slots=True)
class Match:
    """An eligible candidate index or the reason to keep the caller's fallback."""
    index: int | None
    status: str
    observations: int


class Consensus:
    """Abstain outside a table of unambiguous, frequently observed option sets.

    A feature pattern is the unordered multiset of *all* available rows.
    An outcome on one set cannot silently license a different set. Frequency
    is a count of observations, with no implied independence or guarantee.
    """

    def __init__(self, columns: tuple[str, ...], examples: Iterable[Observation], *, minimum: int):
        _names(columns)
        if type(minimum) is not int or not 1 <= minimum <= 1_000_000:
            raise ValueError("Invalid minimum observation count")
        self.columns, self.minimum = columns, minimum
        patterns = {}
        for observation in pool(examples):
            _features(observation.rows, len(columns))
            frequencies = patterns.setdefault(observation.rows, Counter())
            frequencies[observation.rows[observation.label]] += observation.count
        if not patterns:
            raise ValueError("No observations for consensus")
        self._patterns = {rows: (labels.total(), next(iter(labels)) if len(labels) == 1 else None)
                          for rows, labels in patterns.items()}

    def match(self, rows: Rows) -> Match:
        _features(rows, len(self.columns))
        count, candidate = self._patterns.get(tuple(sorted(rows)), (0, None))
        if not count:
            return Match(None, "unseen", 0)
        if count < self.minimum:
            return Match(None, "rare", count)
        if candidate is None:
            return Match(None, "conflicting", count)
        if rows.count(candidate) != 1:
            return Match(None, "ambiguous", count)
        return Match(rows.index(candidate), "supported", count)
