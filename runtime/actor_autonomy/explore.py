"""Choose a short verified prefix to an untried public action during training."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import random

from .learning import Experience, RivalTurn, _check_state


@dataclass(frozen=True, slots=True)
class PlannedMove:
    key: str
    legal: tuple[str, ...]
    action: str

    def __post_init__(self):
        _check_state(self.key, self.legal)
        if self.action not in self.legal:
            raise ValueError("An exploration target must be legal")

    def check(self, key, legal):
        """Refuse to replay from a different observation or changed mask."""
        _check_state(key, legal)
        if key != self.key or set(legal) != set(self.legal):
            raise ValueError("The game diverged from its planned prefix")
        return self.action


class Frontier:
    """A training archive for resettable, deterministic, public alternating games.

    Run both seats in the same cooperating training harness. No state cloning,
    simulator internals or opponent messages. A plan has a measured prefix
    and exactly one novel last action. Do not share plans with test agents.
    """
    def __init__(self, *, limit=10_000, depth=64):
        if type(limit) is not int or not 1 <= limit <= 100_000 or type(depth) is not int or not 1 <= depth <= 256:
            raise ValueError("Invalid exploration budget")
        self.limit, self.depth = limit, depth
        self._origin = None
        self._masks = {}
        self._paths = {}
        self._edges = {}
        self._missing = {}

    @property
    def complete(self):
        return self._origin is not None and not self._missing

    @property
    def observed(self):
        return len(self._edges)

    @property
    def states(self):
        return len(self._masks)

    def untried(self, key, legal):
        _check_state(key, legal)
        if key in self._masks and set(legal) != set(self._masks[key]):
            raise ValueError("A public state must have one mask")
        return tuple(a for a in legal if (key, a) not in self._edges)

    def record(self, rows: Sequence[Experience]):
        """Validate a completed public episode atomically, then extend the archive."""
        if not isinstance(rows, Sequence) or not 1 <= len(rows) <= self.depth:
            raise ValueError("Expected a bounded episode")
        added, states = [], set()
        for i, row in enumerate(rows):
            if not isinstance(row, Experience) or row.progress != 0 or row.ticks != 1:
                raise ValueError("Require an unshaped one-ply record")
            if (row.key in states or i == 0 and self._origin is not None and row.key != self._origin
                    or i and (rows[i-1].next_key != row.key or set(rows[i-1].next_legal) != set(row.legal))):
                raise ValueError("Broken public path or repeated position")
            states.add(row.key)
            if i + 1 < len(rows) and isinstance(row, RivalTurn):
                result = row.next_key
            elif i + 1 == len(rows) and row.status == "terminated" and -1 <= row.outcome <= 1:
                result = row.outcome
            else:
                raise ValueError("Require opposing turns ending with a measured result")
            self.untried(row.key, row.legal)
            if self._edges.get((row.key, row.action), result) != result:
                raise ValueError("Observed conflicting outcomes for the same public action")
            added.append((PlannedMove(row.key, tuple(sorted(row.legal)), row.action), result))
        if len(self._masks) + sum(k not in self._masks for k in states) > self.limit:
            raise ValueError("State capacity exceeded")

        self._origin = rows[0].key
        path = []
        before = self.observed
        for target, result in added:
            key, action = target.key, target.action
            if key not in self._masks:
                self._masks[key] = target.legal
                self._missing[key] = set(target.legal)
            if key not in self._paths or len(path) < len(self._paths[key]):
                self._paths[key] = tuple(path)
            if key in self._missing:
                self._missing[key].discard(action)
                if not self._missing[key]:
                    del self._missing[key]
            self._edges[key, action] = result
            path.append(target)
        return self.observed - before

    def plan(self, rng: random.Random) -> tuple[PlannedMove, ...]:
        """Prefer the shortest observed prefixes. Break ties with a private RNG."""
        if not self._missing:
            return ()
        shortest = min(len(self._paths[k]) for k in self._missing)
        key = rng.choice(sorted(k for k in self._missing if len(self._paths[k]) == shortest))
        action = rng.choice(sorted(self._missing[key]))
        return self._paths[key] + (PlannedMove(key, self._masks[key], action),)
