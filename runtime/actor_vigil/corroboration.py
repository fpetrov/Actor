"""Compare secondary witness advice without overruling an existing ballot."""
from __future__ import annotations

from dataclasses import dataclass

from actor_autonomy import conditional
from . import claims


COLUMNS = claims.FEATURES["support"] + claims.FEATURES["source"]
METHODS = ("evidence", "automatic", "additional", "high", "unanimous", "guarded")


@dataclass(frozen=True, slots=True)
class Policies:
    model: conditional.Model
    support: conditional.Consensus
    threshold: float
    high_threshold: float

    def __post_init__(self):
        if (self.support.columns != COLUMNS or self.model.columns != COLUMNS
                or type(self.threshold) is not float or type(self.high_threshold) is not float
                or not .5 < self.threshold < self.high_threshold <= 1):
            raise ValueError("Different witness columns or invalid cutoffs")

    def compare(self, rows: conditional.Rows, established: int | None):
        """All options are local candidate indices. No ground truth input."""
        if established is not None and (type(established) is not int or not 0 <= established < len(rows)):
            raise ValueError("Unknown baseline candidate")
        match = self.support.match(rows)
        probs = self.model.probabilities(rows)

        def index(threshold):
            k = claims.decide(tuple(range(1, len(rows) + 1)), probs, threshold)
            return k - 1 if k else None

        def fallback(proposed):
            return proposed if established is None else established

        suggested = index(self.threshold)
        supported = match.index if match.index == suggested else None
        return dict(evidence=established, automatic=suggested, additional=fallback(suggested),
                    high=fallback(index(self.high_threshold)), unanimous=fallback(match.index),
                    guarded=fallback(supported)), match.status
