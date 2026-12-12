"""Choose a direct route or a single scheduled connection from owner estimates.

Times are relative to the current observation in seconds. The planner
cannot issue commands. The adapter must recheck eligibility before boarding
and verify arrival separately from the cost of using a connection.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .port import identifier


def _duration(value):
    if type(value) not in (int, float) or not 0 <= value <= 86_400:
        raise ValueError("Expected a nonnegative duration up to one day")


@dataclass(frozen=True, slots=True)
class Transfer:
    entry: str
    exit: str
    access: float
    crossing: float
    onward: float
    ready_in: float = 0.

    def __post_init__(self):
        if identifier(self.entry) == identifier(self.exit):
            raise ValueError("A connection needs distinct endpoints")
        for v in (self.access, self.crossing, self.onward, self.ready_in):
            _duration(v)


@dataclass(frozen=True, slots=True)
class Route:
    transfer: Transfer | None
    estimate: float
    direct: float
    on_time: bool

    @property
    def saving(self):
        return self.direct - self.estimate


def choose(direct: float, offers: Iterable[Transfer], *, horizon: float,
           minimum_saving: float = 0., reserve: float = 0., access_factor: float = 1.) -> Route:
    """Minimise time, with bounded access risk and no deliberate idle time.

    A transfer must become available by the expected approach time without
    relying on a detour. Its total estimate includes a reserve and extra
    allowance on both walking legs. Keep going directly when no transfer
    saves enough time or a transfer would exceed the planning horizon.
    """
    for value in (direct, horizon, minimum_saving, reserve):
        _duration(value)
    if type(access_factor) not in (int, float) or not 1 <= access_factor <= 8:
        raise ValueError("Invalid access allowance")
    best = None
    for i, item in enumerate(offers):
        if i >= 256 or not isinstance(item, Transfer):
            raise ValueError("Supply at most 256 transfer options")
        if item.ready_in > item.access:
            continue
        elapsed = (item.access + item.onward) * access_factor + item.crossing + reserve
        if elapsed > horizon or elapsed >= direct or direct - elapsed < minimum_saving:
            continue
        # Prefer committing sooner when equally good, with stable ties
        # even for adapters that enumerate their endpoints in a different order.
        key = (elapsed, item.access, item.entry, item.exit, item.onward, item.crossing, item.ready_in)
        if best is None or key < best[0]:
            best = key, item
    if best is None:
        return Route(None, direct, direct, direct <= horizon)
    return Route(best[1], best[0][0], direct, True)
