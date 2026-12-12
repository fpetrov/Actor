"""A reloadable legal action map distilled from measured public moves."""
from __future__ import annotations

from types import MappingProxyType

from . import board


class CellTable:
    spec = "actor.tictactoe.moves.v1"

    def __init__(self, mapping):
        if type(mapping) is not dict or not 1 <= len(mapping) <= 4096:
            raise ValueError("Expected a bounded move table")
        choices = {}
        for key, moves in mapping.items():
            if type(key) is not str or type(moves) is not list or not moves or any(type(i) is not int for i in moves):
                raise ValueError("Expected cell indices")
            code = board.encode(key)
            if code.key != key or sorted(set(moves)) != moves or not set(moves) <= set(board.moves(key)):
                raise ValueError("Noncanonical or illegal move")
            labels = {code.groups[i] for i in moves}
            if code.expand(labels) != tuple(moves):
                raise ValueError("Asymmetric action group")
            choices[key] = tuple(sorted(labels))
        self._choices = MappingProxyType(choices)

    def __call__(self, state):
        code = board.encode(state)
        return code.expand(self._choices[code.key]) if code.key in self._choices else board.moves(state)

    def export(self):
        return {"spec": self.spec, "choices": {k: list(self(k)) for k in self._choices}}

    @classmethod
    def restore(cls, data):
        if type(data) is not dict or set(data) != {"spec", "choices"} or data["spec"] != cls.spec:
            raise ValueError("Unknown move table")
        return cls(data["choices"])

    @classmethod
    def distill(cls, examples, choose):
        # The keys must come from replay, never from the exhaustive evaluator.
        return cls({key: list(choose(key)) for key in sorted({e.key for e in examples})})
