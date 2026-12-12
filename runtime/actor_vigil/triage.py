"""Who might be able to help, from a single traveller's position?"""
from __future__ import annotations

from dataclasses import dataclass
import math

from actor_autonomy.allocation import Bid, allocate


@dataclass(frozen=True, slots=True)
class Point:
    ref: int
    x: float
    y: float

    def distance(self, other):
        return math.hypot(self.x - other.x, self.y - other.y)


def candidate(a, b, radius):
    d = a.distance(b)
    if d <= radius:
        return Bid(f"person.{a.ref:03}", f"patient.{b.ref:03}", round(d))


def choices(workers, patients, *, radius, prefer):
    """Return estimates. The caller must take only its own local choice."""
    if len(workers) > 8 or len(patients) > 24 or not 0 < radius <= 4096:
        raise ValueError("Outside a Vigil neighbourhood")
    if (len({p.ref for p in workers}) != len(workers) or len({p.ref for p in patients}) != len(patients)
            or {p.ref for p in workers} & {p.ref for p in patients}):
        raise ValueError("Expected distinct participants and tasks")
    bids = (b for a in workers for p in patients if (b := candidate(a, p, radius)) is not None)
    return {int(b.worker[7:]): int(b.task[8:]) for b in allocate(bids, prefer=prefer)}


def select(me, seen, patients, *, radius=560, prefer="total"):
    """Re-plan with the visible subset. No global table or reservation."""
    if not patients:
        return 0
    if prefer == "nearest" or len(seen) == 0:
        near = min(patients, key=lambda b: (me.distance(b), b.ref))
        return near.ref if me.distance(near) <= radius else 0
    return choices((me, *seen), patients, radius=radius, prefer=prefer).get(me.ref, 0)
