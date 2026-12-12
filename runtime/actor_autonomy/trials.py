"""A contextual bandit from complete, matched interventions in a simulator.

A block can contain several correlated units, such as participants sharing
one environment start. Keep that dependence when comparing available options.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from statistics import fmean
from types import MappingProxyType
from typing import Iterable, Mapping

from .port import identifier


def _reward(x):
    if type(x) not in (int, float) or not 0 <= x <= 1:
        raise ValueError("Measure finite rewards in [0, 1]")
    return float(x)


@dataclass(frozen=True, slots=True)
class Trial:
    """All interventions for one unit and context under one starting condition."""
    block: str
    unit: str
    context: str
    rewards: Mapping[str, float]

    def __post_init__(self):
        for key in (self.block, self.unit, self.context):
            identifier(key)
        if not isinstance(self.rewards, Mapping) or not 2 <= len(self.rewards) <= 32:
            raise ValueError("A trial compares 2 to 32 actions")
        values = {identifier(k): _reward(v) for k, v in self.rewards.items()}
        object.__setattr__(self, "rewards", MappingProxyType(values))


@dataclass(frozen=True, slots=True)
class Estimate:
    """Each tuple is in the order of actions. The first action is the reference."""
    actions: tuple[str, ...]
    units: int
    blocks: int
    means: tuple[float, ...]
    gains: tuple[float, ...]
    worst_omission: tuple[float, ...] | None
    choice: str

    def select(self, legal: tuple[str, ...]):
        """Abstain outside the exact action mask and reference order."""
        return self.choice if legal == self.actions else None


def compare(trials: Iterable[Trial], actions: tuple[str, ...], *, minimum: int,
            margin: float = 0., pooled: bool = False) -> dict[str, Estimate]:
    """Fit one conservative recommendation per context or a single 'pooled' row.

    Blocks receive equal weight. Rank by mean gain, retaining a challenger only
    if deleting any single block still beats the reference by at least margin.
    This stability check makes no independence or confidence claim.
    """
    if (type(actions) is not tuple or not 2 <= len(actions) <= 32
            or len(set(map(identifier, actions))) != len(actions)
            or type(minimum) is not int or not 2 <= minimum <= 50_000 or type(pooled) is not bool):
        raise ValueError("Invalid comparison plan")
    margin = _reward(margin)
    seen = set()
    groups = {}
    for entry in trials:
        if not isinstance(entry, Trial) or entry.rewards.keys() != set(actions):
            raise ValueError("Each trial must have exactly the planned alternatives")
        key = (entry.block, entry.unit)
        if key in seen or len(seen) >= 50_000:
            raise ValueError("Duplicate unit in a block or too many trials")
        seen.add(key)
        context = "pooled" if pooled else entry.context
        groups.setdefault(context, {}).setdefault(entry.block, []).append(entry.rewards)
    output = {}
    for context, blocks in sorted(groups.items()):
        count = len(blocks)
        means = {a: [fmean(unit[a] for unit in blocks[b]) for b in sorted(blocks)] for a in actions}
        gains, stability = [], []
        choice, best = actions[0], 0.
        for name in actions:
            diff = [x - y for x, y in zip(means[name], means[actions[0]], strict=True)]
            gain = fmean(diff)
            gains.append(gain)
            if count > 1:
                # The least favourable deletion removes the largest paired gain.
                omitted = (math.fsum(diff) - max(diff)) / (count - 1)
                stability.append(omitted)
                if count >= minimum and omitted >= margin and gain > best:
                    choice, best = name, gain
        output[context] = Estimate(actions, sum(map(len, blocks.values())), count,
            tuple(fmean(means[a]) for a in actions), tuple(gains),
            tuple(stability) if stability else None, choice)
    return output
