"""Bounded planning over deterministic exchanges supplied by a host.

Each transition predicts an inventory state from public rules. Search has
no execution port. A caller must still observe and verify each actual step.
"""
from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
from typing import Callable, Generic, Hashable, Iterable, Literal, TypeVar

from .port import identifier

State = TypeVar("State", bound=Hashable)


@dataclass(frozen=True)
class Exchange(Generic[State]):
    name: str
    station: str
    price: int
    after: State

    def __post_init__(self):
        identifier(self.name)
        identifier(self.station)
        if type(self.price) is not int or not 0 <= self.price <= 1_000_000:
            raise ValueError("Nonnegative integer prices required")


@dataclass(frozen=True)
class Quote(Generic[State]):
    status: Literal["found", "exhausted", "limit"]
    expanded: int
    path: tuple[Exchange[State], ...] = ()

    @property
    def price(self):
        return sum(e.price for e in self.path)

    @property
    def visits(self):
        return sum(i == 0 or e.station != self.path[i-1].station for i, e in enumerate(self.path))


def quote(start: State, done: Callable[[State], bool],
          offers: Callable[[State], Iterable[Exchange[State]]], *, budget: int,
          prefer: Literal["price", "visits"] = "price", steps=8, expansions=256) -> Quote[State]:
    """Cheapest feasible path or fewest station visits, within the transaction horizon.

    Equal prices favour fewer visits and then fewer steps. Under a visits
    objective ties prefer fewer steps and then lower prices. Budget and
    step count are constraints under both objectives, so keep both in the
    search state. An expansion limit makes no claim about feasibility.
    """
    if (type(budget) is not int or not 0 <= budget <= 1_000_000 or prefer not in ("price", "visits")
            or type(steps) is not int or not 1 <= steps <= 32
            or type(expansions) is not int or not 1 <= expansions <= 4096):
        raise ValueError("Invalid procurement limits")
    serial = count()
    todo = [((0, 0, 0), next(serial), start, "", 0, 0, ())]
    best = {(start, "", 0, 0): 0}
    expanded = 0
    while todo:
        _, _, state, last, paid, visits, path = heappop(todo)
        if best[state, last, paid, len(path)] != visits:
            continue
        if done(state):
            return Quote("found", expanded, path)
        if len(path) == steps:
            continue
        if expanded >= expansions:
            return Quote("limit", expanded)
        expanded += 1
        for index, offer in enumerate(offers(state)):
            if index >= 64:
                raise ValueError("Supply at most 64 exchanges per state")
            total = paid + offer.price
            if total > budget or offer.after == state:
                continue
            stops = visits + int(last != offer.station)
            size = len(path) + 1
            key = offer.after, offer.station, total, size
            if best.get(key, size + 1) <= stops:
                continue
            best[key] = stops
            rank = (total, stops, size) if prefer == "price" else (stops, size, total)
            heappush(todo, (rank, next(serial), offer.after, offer.station, total, stops, (*path, offer)))
    return Quote("exhausted", expanded)
