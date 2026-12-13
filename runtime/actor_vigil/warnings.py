"""Bounded attention to a danger call. Only the listener's own receipts are visible."""
from __future__ import annotations

import math

DELAYS = {"notice": None, "heed": 0., "delayed": 6.}
DURATION = 3.


class Warning:
    """One non-extending interval per night, measured from the first call."""

    def __init__(self, conduct):
        self.delay = DELAYS[conduct]
        self.day = self.number = 0
        self.when = 0.
        self.approach = False
        self.rows = []

    def blocked(self, now):
        if not self.approach or self.delay is None or not self.number:
            return False
        age = now - self.when
        if not self.delay <= age < self.delay + DURATION:
            return False
        row = self.rows[-1]
        millis = int(age * 1000)
        if row["first_ms"] is None:
            row["first_ms"] = millis
        row["last_ms"] = millis
        return True

    def observe(self, book, previous, x, extra, now):
        self.approach = False
        if self.day != x["day"]:
            self.day, self.number = x["day"], 0
        if not book or x["role"] != "villager" or x["phase"] != "night":
            return False
        if not self.number and book.last > previous:
            warning = next((r for r in book.turns if r.number > previous and r.day == self.day
                            and r.mode == "call" and r.intent == "danger" and r.speaker in book.others), None)
            if warning and math.isfinite(warning.when) and warning.when <= now:
                self.number, self.when = warning.number, warning.when
                self.rows.append(dict(day=self.day, number=self.number, revision=x["revision"],
                                      first_ms=None, last_ms=None))
        # Never withhold a direct treatment, or cancel an approach already
        # under way. An untrusted warning changes no one's identity or risk.
        self.approach = bool(x["patient"] and x["item.bandage"] and extra["patient_range"] > 23
                             and x["can_move"] and not x["can.rescue"] and not x["out"] and not x["bench"]
                             and not x["busy"] and not x["changing"] and not x["bleeding"] and not x["wounded"])
        return self.blocked(now)
