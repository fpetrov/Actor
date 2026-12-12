"""Outcome intervals from a partial, public, deterministic game graph.

The assumptions are strict. Play must alternate between two opponents, all
payoffs are zero-sum in [-1,1], state keys are Markov, masks are complete,
and the graph is acyclic. No unobserved action has an assumed payoff.
"""
from __future__ import annotations

from collections.abc import Iterable
from graphlib import TopologicalSorter
from typing import NamedTuple

from .learning import Experience, RivalTurn, _check_state


class Interval(NamedTuple):
    low: float
    high: float

    def opposite(self):
        return Interval(-self.high, -self.low)


UNKNOWN = Interval(-1., 1.)


class ReplyBounds:
    """Compute bottom-up bounds once per offline dataset.

    Worst and best here refer to missing edges, assuming *optimal* replies.
    The lower bound for an action only applies if the learner can also follow
    through. Choose a maximal lower bound again on every later own turn.
    """
    def __init__(self, data: Iterable[Experience], *, limit=100_000):
        if type(limit) is not int or not 1 <= limit <= 1_000_000:
            raise ValueError("Use a bounded state count")
        masks, edges = {}, {}
        graph = TopologicalSorter()

        def register(key, mask):
            legal = tuple(sorted(mask))
            if masks.setdefault(key, legal) != legal:
                raise ValueError("A public state must always have the same action mask")
            if len(masks) > limit:
                raise ValueError("Game graph exceeds its state limit")
            graph.add(key)

        for row in data:
            if not isinstance(row, Experience) or row.progress != 0 or row.ticks != 1:
                raise ValueError("Expected a raw one-ply observation")
            register(row.key, row.legal)
            if row.status == "truncated":
                continue
            if isinstance(row, RivalTurn):
                register(row.next_key, row.next_legal)
                graph.add(row.key, row.next_key)
                value = row.next_key
            elif row.status == "terminated" and -1 <= row.outcome <= 1:
                value = Interval(row.outcome, row.outcome)
            else:
                raise ValueError("Expected a public opposing turn or bounded final reward")
            if edges.setdefault((row.key, row.action), value) != value:
                raise ValueError("Observed two results for a deterministic action")

        self.states = len(masks)
        self.observed = len(edges)
        self._values = {}
        self._bounds = {}
        for key in graph.static_order():
            options = {}
            for name in masks[key]:
                result = edges.get((key, name), UNKNOWN)
                options[name] = self._values[result].opposite() if isinstance(result, str) else result
            self._bounds[key] = options
            self._values[key] = Interval(max(x.low for x in options.values()), max(x.high for x in options.values()))

    def actions(self, key: str, legal: tuple[str, ...]) -> dict[str, Interval]:
        _check_state(key, legal)
        result = self._bounds.get(key)
        if result is None:
            return dict.fromkeys(legal, UNKNOWN)
        if result.keys() != set(legal):
            raise ValueError("Inconsistent public action mask")
        return dict(result)

    def state(self, key: str) -> Interval:
        return self._values.get(key, UNKNOWN)
