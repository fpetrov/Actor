"""One civilian observer's opportunities for night care, for grading after play."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import time

from actor_vigil.play import BEAST, distance


# Mutually exclusive states of the *observer*, independent of how many other
# people are hurt. A nonzero count here never certifies a clear walking route.
STATES = ("unable", "empty", "direct", "exposed", "clear")
STOPS = ("boundary", "unable", "empty", "changed", "contact", "refuge", "other")
GROUPS = ("resident", "guest")
MAX_GAP = .5


def disabled(x):
    return (not x["can_move"] or x["wounded"] or x["bleeding"] or x["out"]
            or x["bench"] or x["changing"] or x["busy"])


def state(x):
    if disabled(x):
        return "unable"
    if not x["item.bandage"]:
        return "empty"
    if x["can.rescue"]:
        return "direct"
    return "exposed" if 0 <= x["risk"] <= 130 else "clear"


def interrupted(decision):
    """Conditions at return, not an attribution of why a Skill was stopped."""
    after, x = decision.after, decision.after.facts
    if x["phase"] != "night" or x["day"] != decision.before.facts["day"] or after.status != "playing":
        return "boundary"
    if disabled(x):
        return "unable"
    if not x["item.bandage"]:
        return "empty"
    if x["wound"] != decision.incident:
        return "changed"
    if x["local_aid"] or x["patient_range"] <= 23:
        return "contact"
    return "refuge" if x["refuge"] else "other"


@dataclass(slots=True)
class Episode:
    ref: int
    began: float
    equipped: bool = False
    contact: float | None = None
    cleared: bool = False
    missing: bool = False
    unseen: bool = False


class Observer:
    """Never merge people or local incident numbers across observations by different owners."""

    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self.scope = self.last = self.previous = None
        self.day = None
        self.ended = self.hurt = False
        self.current = {}
        self.episodes = []
        self.totals = Counter()

    def __call__(self, frame, v):
        if self.scope is None:
            self.scope = frame.boundary[:2]
        if self.scope != frame.boundary[:2]:
            raise ValueError("Mixed care observers or watches")
        x = frame.facts
        if x["role"] != "villager":
            return
        if self.ended:
            if frame.status != "terminated":
                raise ValueError("Reopened finished care diary")
            return
        rev = x["revision"]
        if self.last is not None and rev <= self.last:
            if rev < self.last or frame.status == "terminated":
                raise ValueError("Out of order care observations")
            return
        self.last = rev
        now = self.clock()
        if self.previous:
            then, labels = self.previous
            if now < then or not math.isfinite(now):
                raise ValueError("Invalid observation clock")
            dt = min(now - then, MAX_GAP)
            if labels:
                self.totals["uncounted_s"] += now - then - dt
                for label in labels:
                    self.totals[label + "_s"] += dt
        self.previous = (now, ())
        if frame.status == "terminated":
            self.ended = True
            self.totals["last_hurt_and_out"] += self.hurt and x["out"]
            return
        if x["day"] != self.day:
            # Sight of a healthy traveller on a later night cannot settle
            # what happened at the end of the earlier series of observations.
            self.current.clear()
            self.hurt = False
            self.day = x["day"]
        if frame.status != "playing" or x["phase"] != "night" or x["out"]:
            return
        self.totals["samples"] += 1
        labels = ["night"]
        if x["wounded"]:
            self.totals["self_wounds"] += not self.hurt
            labels.append("self_wounded")
        elif self.hurt:
            self.totals["self_up"] += 1
        self.hurt = x["wounded"]
        people = {p.ref: p for p in v.nearby.people if p.ref != BEAST and not p.flying}
        for ref, episode in tuple(self.current.items()):
            if ref not in people:
                episode.unseen = True
            elif not people[ref].wounded:
                episode.cleared = True
                del self.current[ref]
        sick = [p for p in people.values() if p.wounded]
        if sick:
            condition = state(x)
            labels.extend(("patient", condition))
            if x["heard_request"]:
                labels.append("request")
            if len(sick) > 1:
                labels.append("several")
            for p in sick:
                if p.ref not in self.current:
                    e = self.current[p.ref] = Episode(p.ref, now)
                    self.episodes.append(e)
                e = self.current[p.ref]
                e.missing |= e.unseen
                if condition in ("unable", "empty"):
                    continue
                e.equipped = True
                # Proximity only. The game still checks geometry and focus.
                if e.contact is None and distance(v.watch.position, p.at) < 29:
                    e.contact = now - e.began
        self.previous = (now, labels)

    def record(self, d):
        x = d.before.facts
        if x["role"] != "villager" or x["phase"] != "night":
            return
        if d.choice == "approach":
            self.totals["approaches"] += 1
            if d.result.reason == "cancelled":
                self.totals["cancelled"] += 1
                self.totals["after_" + interrupted(d)] += 1
        if d.choice == "rescue":
            self.totals["attempts"] += 1
            if d.result.status == "succeeded" and d.result.confirmed > 0:
                self.totals["treated"] += 1

    def counts(self, members):
        if not self.ended:
            raise ValueError("Missing final observation for care diary")
        totals = self.totals.copy()
        for e in self.episodes:
            group = "guest" if e.ref in members else "resident"
            totals[group + "_seen"] += 1
            totals[group + "_equipped"] += e.equipped
            totals[group + "_reappeared_hurt"] += e.missing
            totals[group + "_up"] += e.cleared
            totals[group + "_uncertain"] += not e.cleared
            if e.contact is not None:
                totals[group + "_near"] += 1
                totals[group + "_to_near_s"] += e.contact
        check(totals)
        return totals


def check(row):
    """Published aggregates are anonymous, retain partitions even on a short watch."""
    x = Counter(row)
    if any(type(n) not in (int, float) or n < 0 or not math.isfinite(n) for n in row.values()):
        raise ValueError("Impossible care counts or durations")
    if (not math.isclose(sum(x[s + "_s"] for s in STATES), x["patient_s"], abs_tol=1e-4)
            or x["night_s"] + 1e-4 < max(x["patient_s"], x["self_wounded_s"])
            or x["patient_s"] + 1e-4 < max(x["several_s"], x["request_s"])
            or x["self_up"] > x["self_wounds"] or x["treated"] > x["attempts"]
            or x["cancelled"] > x["approaches"] or sum(x["after_" + s] for s in STOPS) != x["cancelled"]):
        raise ValueError("Inconsistent night record")
    for g in GROUPS:
        if (x[g + "_seen"] != x[g + "_up"] + x[g + "_uncertain"]
                or x[g + "_reappeared_hurt"] > x[g + "_seen"]
                or not x[g + "_near"] <= x[g + "_equipped"] <= x[g + "_seen"]):
            raise ValueError("Inconsistent local patient episodes")
