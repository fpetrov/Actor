"""Remember one public landmark approached on foot in the traveller's own day."""
from __future__ import annotations

import math

from .dialogue import LANDMARKS, MILL


class LastStop:
    """A coarse recollection, never a route, witness or proof of innocence.

    Being placed beside a door at spawn, joining a council, or hearing
    someone mention a location does not establish having walked there.
    """

    def __init__(self):
        self.place = ""
        self._break_path()

    def _break_path(self):
        self.previous = None
        self.approached = set()
        self.candidate = None

    def observe(self, v, now):
        w = v.watch
        if (v.phase != "day" or not w.can_move or w.wounded or w.out or w.changing
                or w.transformed or w.flight_remaining > 0 or not w.HasField("position")):
            if self.previous is not None:
                self._break_path()
            return
        xy = w.position.x, w.position.y
        if self.previous is not None:
            at, then = self.previous
            dt = now - then
            # Discard a partial approach after a gap or a discontinuity in
            # the owner's position. An earlier completed stop stays valid.
            if not 0 <= dt <= .65 or math.dist(xy, at) > 24 + dt * 165:
                self._break_path()
        self.previous = xy, now
        close = []
        for name in LANDMARKS:
            if name == "mill":
                point = MILL
            elif v.work.HasField(name):
                door = getattr(v.work, name)
                point = door.x, door.y
            else:
                self.approached.discard(name)
                continue
            d = math.dist(point, xy)
            if d >= 80:
                self.approached.add(name)
            elif d <= 42 and name in self.approached:
                close.append((d, name))
        if not close:
            self.candidate = None
            return
        _, place = min(close)
        if self.candidate is None or self.candidate[0] != place:
            self.candidate = place, now
        elif now - self.candidate[1] >= .25:
            self.place = place
            self.approached.discard(place)
            self.candidate = None
