"""Who might be able to help, from a single traveller's position?"""
from __future__ import annotations

from dataclasses import dataclass
import math

from actor_autonomy.allocation import Bid, allocate

from .play import identified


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

MODES = ("signal", "greedy", "total", "pledges")


@dataclass(slots=True)
class Attempt:
    wound: str
    start: float
    progress: float
    closest: float


class Care:
    """Hold a backup briefly. Never let one unreliable helper suppress aid indefinitely."""
    def __init__(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown aid profile")
        self.mode = mode
        self.attempts = {}

    def standby(self, ref, wound, gap, now):
        a = self.attempts.get(ref)
        if not a or a.wound != wound:
            a = self.attempts[ref] = Attempt(wound, now, now, gap)
        if now - a.start >= 2.5 or now - a.progress >= 1.2:
            return False
        if gap <= a.closest - 8:
            a.closest, a.progress = gap, now
        return True

    def fields(self, v, book, x, y, wounds, now):
        if (book is None or book.cursed or v.phase != "night" or not x["can_move"] or x["out"]
                or x["bleeding"] or x["wounded"] or x["changing"] or x["busy"] or x["bench"]
                or not x["item.bandage"]):
            return {}
        answer = dict(aid_policy=self.mode, assisting=0, other_helpers=0, redirected=False,
                      expired_offer=False, spoken_helper=False)
        if (not x["patient"] or self.mode == "signal" or y["local_aid"] or y["patient_range"] <= 29):
            return answer
        me = Point(book.me, x["x"], x["y"])
        helpers, cases = [], []
        messages = set()
        if self.mode == "pledges":
            messages = {r.speaker for r in book.turns if r.day == book.day and r.mode != "council"
                        and r.intent in ("respond", "attend") and 0 <= now - r.when <= 4}
        for n in v.nearby.people:
            if n.flying or not identified(n.ref):
                continue
            point = Point(n.ref, n.at.x, n.at.y)
            if n.wounded:
                cases.append(point)
            elif (n.ref in book.others and not n.restrained and not n.bleeding and n.ref not in book.direct
                  and (n.in_hand == "Bandage" or n.ref in messages) and book.risk(n.ref) <= .5
                  and book.trust(n.ref) >= .45):
                helpers.append(point)
                if n.in_hand != "Bandage":
                    answer["spoken_helper"] = True
        if not helpers or not cases:
            return answer
        mode = "total" if self.mode == "pledges" else self.mode
        match = choices((me, *helpers), cases, radius=560, prefer=mode)
        chosen = match.get(book.me)
        patient = x["patient"]
        answer["other_helpers"] = len(helpers)
        if chosen == patient:
            return answer
        primary = next((p for p in helpers if match.get(p.ref) == patient), None)
        if chosen:
            case = next(p for p in cases if p.ref == chosen)
            answer.update(patient=chosen, patient_range=me.distance(case), local_aid=False,
                          wound=f"patient.{chosen}.{wounds[chosen]}", redirected=True)
        elif primary and not y["refuge"] and not 0 <= y["risk"] <= 130:
            current = next(p for p in cases if p.ref == patient)
            if self.standby(patient, y["wound"], current.distance(primary), now):
                answer["assisting"] = primary.ref
            else:
                answer["expired_offer"] = True
        return answer
