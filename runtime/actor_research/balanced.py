"""Compare choices within a fixed menu with one occurrence of each correct answer."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import permutations
from math import factorial


@dataclass(frozen=True, slots=True)
class Block:
    """A menu is shared only within a block. Every option must be correct once."""
    options: tuple[str, ...]
    correct: tuple[int, ...]

    def __post_init__(self):
        if (type(self.options) is not tuple or type(self.correct) is not tuple or not 2 <= len(self.options) <= 6
                or any(type(s) is not str or not s.strip() for s in self.options)
                or len(set(self.options)) != len(self.options)
                or not self.valid(self.correct) or len(set(self.correct)) != len(self.correct)):
            raise ValueError("Require fixed menu and balanced target permutation")

    def valid(self, actions):
        return (type(actions) in (tuple, list) and len(actions) == len(self.options)
                and all(type(j) is int and 0 <= j < len(self.options) for j in actions))

    def distribution(self, actions):
        if not self.valid(actions):
            raise ValueError("One available action per item required")
        return Counter(sum(a == b for a, b in zip(actions, order, strict=True))
                       for order in permutations(self.correct))


def evaluate(samples):
    """Exact reference by shuffling targets within each block.

    Descriptive only. Fixed templates are shared, not random samples of
    player behavior, so this is not a population-level significance test.
    """
    counts = Counter({0: 1})
    correct = perfect = n = changed = blocks = 0
    for block, actions in samples:
        distribution = block.distribution(actions)
        if sum(distribution.values()) != factorial(len(actions)):
            raise ValueError("Incomplete enumeration")
        updated = Counter()
        for i, x in counts.items():
            for j, y in distribution.items():
                updated[i + j] += x * y
        counts = updated
        solved = sum(i == j for i, j in zip(block.correct, actions, strict=True))
        correct += solved
        perfect += solved == len(actions)
        changed += len(set(actions)) > 1
        blocks += 1
        n += len(actions)
    if not n:
        raise ValueError("No comparison blocks")
    tail = sum(c for k, c in counts.items() if k >= correct) / sum(counts.values())
    return dict(items=n, blocks=blocks, correct=correct, perfect=perfect, accuracy=correct/n,
                varied=changed, menu_only=blocks, surplus=correct - blocks, upper_tail=tail)
