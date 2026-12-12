"""Measure contact after an agreement from one participant's visual samples."""
from __future__ import annotations

from collections import Counter
import math

from actor_vigil import companion
from actor_vigil.play import distance


CAP = .5
BANDS = ("near", "apart", "unseen", "excluded")


class Contact:
    """Use the previous observed state for at most CAP seconds. No interpolation."""
    def __init__(self, view, peer, now):
        echo = companion.acceptance(view, peer)
        if echo is None:
            raise ValueError("Expected an agreed companion")
        w = view.watch
        self.scope = w.stamp.round, w.stamp.day, w.earshot.self
        self.peer, self.receipt = peer, echo.number
        self.start = self.previous = now
        self.until = now + companion.WINDOW
        self.revision = -1
        self.samples = self.reunions = 0
        self.band = self.initial = None
        self.separated = False
        self.seconds = Counter()
        self.sample(view, now)

    def _advance(self, now):
        if not math.isfinite(now) or now < self.previous:
            raise ValueError("Expected a monotone local time")
        elapsed = min(self.until, now) - min(self.until, self.previous)
        if self.band is not None:
            self.seconds[self.band] += min(elapsed, CAP)
            self.seconds["excluded"] += max(0., elapsed - CAP)
        self.previous = now

    def sample(self, view, now):
        w = view.watch
        if self.scope != (w.stamp.round, w.stamp.day, w.earshot.self) or w.stamp.revision < self.revision:
            raise ValueError("Contact measurements require one owner and watch in order")
        if w.stamp.revision == self.revision or now >= self.until:
            return
        self._advance(now)
        self.revision = w.stamp.revision
        self.samples += 1
        person = view.person(self.peer)
        if person is None:
            self.band = "unseen"
        else:
            near = distance(w.position, person.at) <= companion.CLOSE
            self.band = "near" if near else "apart"
            if near and self.separated:
                self.reunions += 1
            self.separated = not near
        if self.initial is None:
            self.initial = self.band

    def finish(self, now):
        if now < self.until:
            raise ValueError("Contact window not complete")
        self._advance(now)
        return dict(samples=self.samples, initial=self.initial, final=self.band, reunions=self.reunions,
                    **{k: round(self.seconds[k], 6) for k in BANDS})
