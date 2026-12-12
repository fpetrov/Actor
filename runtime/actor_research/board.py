"""Owner-relative cell features and an independent evaluator for tictactoe_v3.

Only the evaluator explores hypothetical futures. Replay and controllers
receive a public board, legal choices and outcomes from the external game.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache, lru_cache
from statistics import fmean

EMPTY = "." * 9
CELLS = tuple(f"act.{i}" for i in range(9))
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7),
         (2, 5, 8), (0, 4, 8), (2, 4, 6))
SWAP = str.maketrans("XO", "OX")


def project(owner, obs):
    cells = obs["observation"].reshape(9, 2)
    return {"board": "".join("X" if own else "O" if other else "." for own, other in cells)}


def outcome(owner, score):
    if score not in (-1, 0, 1):
        raise ValueError("Expected a terminal board reward")
    return {-1: "loss", 0: "draw", 1: "win"}[score]


@lru_cache(maxsize=8192)
def moves(board):
    return tuple(i for i, token in enumerate(board) if token == ".")


def _maps():
    for flip in (False, True):
        for count in range(4):
            indices = []
            for i in range(9):
                x, y = divmod(i, 3)
                if flip:
                    x = 2 - x
                for _ in range(count):
                    x, y = y, 2 - x
                indices.append(3 * x + y)
            yield tuple(indices)


TRANSFORMS = tuple(_maps())


@dataclass(frozen=True, slots=True)
class Code:
    key: str
    legal: tuple[str, ...]
    groups: tuple[str, ...]

    def expand(self, allowed):
        return tuple(i for i, action in enumerate(self.groups) if action and action in allowed)


@lru_cache(maxsize=16384)
def encode(board, pooled=True):
    """Group state-action pairs under D4, including ties on symmetric boards."""
    legal = moves(board)
    if len(board) != 9 or not legal or set(board) - set(".XO"):
        raise ValueError("Expected a public non-full board")
    if not pooled:
        return Code(board, tuple(CELLS[i] for i in legal),
                    tuple(name if i in legal else "" for i, name in enumerate(CELLS)))
    # Each transform maps positions in a candidate key back to real cells.
    versions = [("".join(board[i] for i in order), order) for order in TRANSFORMS]
    key = min(pair[0] for pair in versions)
    best = [order for candidate, order in versions if candidate == key]
    groups = tuple(CELLS[min(order.index(i) for order in best)] if i in legal else "" for i in range(9))
    return Code(key, tuple(sorted(set(groups) - {""})), groups)


def _three(board, mark):
    return any(all(board[i] == mark for i in line) for line in LINES)


@lru_cache(maxsize=8192)
def tactic(board):
    for mark in ("X", "O"):
        urgent = tuple(i for i in moves(board) if _three(board[:i] + mark + board[i + 1:], mark))
        if urgent:
            return urgent
    if board[4] == ".":
        return (4,)
    return tuple(i for i in moves(board) if i % 2 == 0) or moves(board)


def next_board(board, cell):
    if cell not in moves(board):
        raise ValueError("Illegal move in transcript")
    return (board[:cell] + "X" + board[cell+1:]).translate(SWAP)


def terminal(board):
    if _three(board, "O"):
        return -1
    return 0 if not moves(board) else None


@cache
def truth(board):
    result = terminal(board)
    return result if result is not None else max(-truth(next_board(board, i)) for i in moves(board))


@cache
def best(board):
    return tuple(i for i in moves(board) if -truth(next_board(board, i)) == truth(board))


@cache
def positions():
    """Count each reachable nonterminal board once, regardless of move order."""
    found = set()

    def visit(board):
        if board in found or terminal(board) is not None:
            return
        found.add(board)
        for cell in moves(board):
            visit(next_board(board, cell))

    visit(EMPTY)
    return tuple(sorted(found))


def audit(choices):
    """Uniform decision states and an exploitability check from each seat."""
    def policy(board):
        action = choices(board)
        if not action or len(action) != len(set(action)) or set(action) - set(moves(board)):
            raise ValueError("A policy must select legal moves")
        return action

    loss, error = [], []
    for board in positions():
        regrets = [truth(board) + truth(next_board(board, i)) for i in policy(board)]
        loss.append(fmean(regrets))
        error.append(fmean(r > 0 for r in regrets))

    @cache
    def against(board, own_turn):
        # The opponent knows the mixed policy but cannot inspect its random draw.
        score = terminal(board)
        if score is not None:
            return score if own_turn else -score
        if own_turn:
            return fmean(against(next_board(board, i), False) for i in policy(board))
        return min(against(next_board(board, i), True) for i in moves(board))

    return {"states": len(loss), "regret": fmean(loss), "blunder": fmean(error),
            "worst_first": against(EMPTY, True), "worst_second": against(EMPTY, False)}


def verify_bounds(graph):
    """Post-fit only. Compare each interval with its exact strategic value."""
    exact = certified = nonloss = width = total = 0
    for board in positions():
        code = encode(board)
        options = graph.actions(code.key, code.legal)
        for i in moves(board):
            interval = options[code.groups[i]]
            value = -truth(next_board(board, i))
            if not interval.low <= value <= interval.high:
                raise ValueError("A claimed bound contradicts the exhaustive evaluator")
            total += 1
            exact += interval.low == interval.high
            width += interval.high - interval.low
            nonloss += value >= 0
            certified += interval.low >= 0
    return {"transitions": total, "resolved": exact / total, "mean_width": width / total,
            "nonloss_covered": certified / nonloss}
