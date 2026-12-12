"""One-observer task allocation. Estimates are neither commands nor reservations.

The host chooses which costs the observer can know or estimate. An absent
edge is forbidden. One job needs one participant, at most one job per
participant. Recompute after material changes, not for every heartbeat.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from .port import identifier

MAX_WORKERS, MAX_TASKS = 32, 64
Preference = Literal["greedy", "total", "latest"]


@dataclass(frozen=True, slots=True, order=True)
class Bid:
    worker: str
    task: str
    cost: int

    def __post_init__(self):
        identifier(self.worker)
        identifier(self.task)
        if type(self.cost) is not int or not 0 <= self.cost < 2**31:
            raise ValueError("Expect a bounded nonnegative integer estimate")


def _greedy(edges):
    busy, taken, result = set(), set(), []
    for bid in sorted(edges, key=lambda e: (e.cost, e.worker, e.task)):
        if bid.worker not in busy and bid.task not in taken:
            busy.add(bid.worker)
            taken.add(bid.task)
            result.append(bid)
    return tuple(sorted(result))


def _matching(matrix):
    """Rectangular Hungarian algorithm with integer duals and extra idle columns."""
    n, m = len(matrix), len(matrix[0])
    # Index zero is the root of each alternating path.
    u, v = [0] * (n+1), [0] * (m+1)
    occupied, previous = [0] * (m+1), [0] * (m+1)
    for start in range(1, n+1):
        occupied[0] = start
        seen, slack = [False] * (m+1), [float("inf")] * (m+1)
        col = 0
        while occupied[col]:
            seen[col] = True
            i = occupied[col]
            row = matrix[i-1]
            delta, link = float("inf"), 0
            for j in range(1, m+1):
                if seen[j]:
                    continue
                cost = row[j-1] - u[i] - v[j]
                if cost < slack[j]:
                    slack[j] = cost
                    previous[j] = col
                if slack[j] < delta:
                    delta, link = slack[j], j
            for j in range(m+1):
                if seen[j]:
                    u[occupied[j]] += delta
                    v[j] -= delta
                else:
                    slack[j] -= delta
            col = link
        while col:
            predecessor = previous[col]
            occupied[col] = occupied[predecessor]
            col = predecessor
    return ((i-1, j-1) for j, i in enumerate(occupied) if j and i)


def allocate(bids: Iterable[Bid], *, prefer: Preference = "total") -> tuple[Bid, ...]:
    """Maximise coverage, then minimise cost. Break ties in stable input-independent order.

    With 'latest', minimise the largest cost before the sum. The 'greedy'
    comparator chooses the cheapest remaining pair and can miss coverage.
    Results from participants with different information can disagree.
    """
    if prefer not in ("greedy", "latest", "total"):
        raise ValueError("Unknown allocation criterion")
    workers, tasks, edges = set(), set(), {}
    for b in bids:
        if not isinstance(b, Bid) or (b.worker, b.task) in edges:
            raise ValueError("Expected one bid per available pair")
        workers.add(b.worker)
        tasks.add(b.task)
        if len(workers) > MAX_WORKERS or len(tasks) > MAX_TASKS:
            raise ValueError("Allocation is too large")
        edges[b.worker, b.task] = b
    if not edges or prefer == "greedy":
        return _greedy(edges.values())
    ordered, jobs = sorted(workers), sorted(tasks)
    layers = sorted({e.cost for e in edges.values()})
    # One real assignment is better than any possible total cost saving.
    idle = len(ordered) * layers[-1] + 1
    invalid = idle + 1

    def solve(limit):
        matrix = [[b.cost if (b := edges.get((w, t))) and b.cost <= limit else invalid
                   for t in jobs] + [idle] * len(ordered) for w in ordered]
        return tuple(sorted(edges[ordered[i], jobs[j]] for i, j in _matching(matrix) if j < len(jobs)))

    best = solve(layers[-1])
    if prefer == "latest" and len(best) > 1:
        lo, hi = 0, len(layers)-1
        while lo < hi:
            middle = (lo + hi) // 2
            alternative = solve(layers[middle])
            if len(alternative) == len(best):
                hi, best = middle, alternative
            else:
                lo = middle + 1
    return best
