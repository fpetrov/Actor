"""Short escape choices from a traveller's own view of Vigil."""
from __future__ import annotations

import math

from .play import BEAST, distance


# Public pixel extent of the valley. No passability or other owners' map
# data is available here. The client chooses the path to a legal point.
WIDTH, HEIGHT = 2048, 1408
CLOSE, CLEAR = 130, 170
STRIDE = 180
TURNS = (0, 49, -49, 81, -81)


def close(view):
    other = view.person(BEAST)
    return (other is not None and not (other.wounded or other.flying or other.restrained)
            and distance(view.watch.position, other.at) <= CLOSE)


def clearance(start, x, y, threat):
    """Straight segment estimate. The client still resolves walls and terrain."""
    dx, dy = x - start.x, y - start.y
    dot = (threat.x - start.x) * dx + (threat.y - start.y) * dy
    t = min(1., max(0., dot / max(1., dx*dx + dy*dy)))
    return math.hypot(start.x + t*dx - threat.x, start.y + t*dy - threat.y)


def next_leg(start, post, threat):
    """Reach a less recently visited area without doubling back through the last encounter."""
    if threat is None:
        return post.x, post.y
    radius = distance(start, threat)
    if radius <= CLOSE or distance(post, threat) <= CLEAR:
        return None
    margin = min(radius - 1., CLEAR)
    if clearance(start, post.x, post.y, threat) >= margin:
        return post.x, post.y
    # A detour is one ordinary waypoint beside the obstruction. Prefer
    # a clear second leg. Re-read the scene before trying that leg.
    dx, dy = (threat.x - start.x) / radius, (threat.y - start.y) / radius
    legs = []
    for side in (260, -260, 345, -345):
        x, y = start.x - dy * side, start.y + dx * side
        if (32 <= x <= WIDTH - 32 and 32 <= y <= HEIGHT - 32
                and clearance(start, x, y, threat) >= margin):
            clear = clearance(post, x, y, threat) >= CLEAR
            cost = math.hypot(post.x - x, post.y - y) + abs(side)
            legs.append((clear, -cost, x, y))
    return max(legs)[2:] if legs else None


def waypoint(pos, threat, turn=0):
    """Prefer a full stride away. Near an edge try a lateral exit.

    Keep the same initial bearing through one journey. An unsuccessful
    approach has different alternatives, even at a corner of the map.
    """
    heading = math.atan2(pos.y - threat.y, pos.x - threat.x)
    before = distance(pos, threat)
    exits = []
    for degrees in TURNS:
        angle = heading + math.radians(degrees)
        x = min(WIDTH - 32, max(32, pos.x + STRIDE * math.cos(angle)))
        y = min(HEIGHT - 32, max(32, pos.y + STRIDE * math.sin(angle)))
        gain = math.hypot(x - threat.x, y - threat.y) - before
        if gain > 40 and math.hypot(x - pos.x, y - pos.y) >= 80:
            exits.append((gain, x, y))
    if not exits:
        # At a corner an outward step can clip down to zero in both
        # dimensions. Pick the less exposed edge, never a line through
        # the pursuer. A longer step can take us past the corner.
        for dx, dy in ((320, 0), (0, 320), (-320, 0), (0, -320)):
            x, y = pos.x + dx, pos.y + dy
            if not (0 <= x < WIDTH and 0 <= y < HEIGHT):
                continue
            along = ((threat.x - pos.x) * dx + (threat.y - pos.y) * dy) / 320
            if along <= before * .72:
                exits.append((math.hypot(x - threat.x, y - threat.y) - before, x, y))
    if not exits:
        return None
    _, x, y = sorted(exits, reverse=True)[turn % len(exits)]
    return x, y


class Escape:
    """Bounded reconsideration of an interrupted or stalled night walk."""
    def __init__(self):
        self.active = False
        self.turn = self.reviews = 0
        self.last = self.progress = -math.inf
        self.origin = None
        self.day = None

    def observe(self, view, now, risk, mobile):
        w = view.watch
        if self.day != w.stamp.day:
            self.day = w.stamp.day
            self.reviews = 0
            self.active = False
        if not mobile or risk < 0 or risk > CLOSE:
            # Brief occlusion or crossing 130 in opposite directions
            # must not continually restart the foreground episode.
            if not mobile or risk > CLEAR or now - self.last > 2:
                self.active = False
            return None, False
        pos, replan = w.position, False
        self.last = now
        if not self.active:
            self.active = True
            self.progress, self.origin = now, pos
            self.turn = 0
            replan = w.route_remaining > 0
        elif distance(self.origin, pos) >= 6:
            self.progress, self.origin = now, pos
        elif now - self.progress >= 1.2 and self.turn < 3:
            self.progress, self.origin = now, pos
            self.turn += 1
            replan = True
        replan = replan and self.reviews < 4
        self.reviews += int(replan)
        return waypoint(pos, view.person(BEAST).at, self.turn), replan
