import pytest

from actor_autonomy.bounds import ReplyBounds
from actor_research import board as b


def test_public_symmetries_preserve_all_decisions_and_pool_ambiguous_positions():
    assert len(set(b.TRANSFORMS)) == 8
    assert len(b.positions()) == 4520
    assert len({b.encode(s).key for s in b.positions()}) == 627
    opening = b.encode(b.EMPTY)
    assert opening.legal == ("act.0", "act.1", "act.4")
    assert opening.expand(("act.0",)) == (0, 2, 6, 8)
    for board in b.positions():
        code = b.encode(board)
        assert code.expand(code.legal) == b.moves(board)
        order = b.TRANSFORMS[3]
        changed = b.encode("".join(board[i] for i in order))
        assert changed.key == code.key
        assert changed.groups == tuple(code.groups[i] for i in order)
        assert set(b.tactic(board)) <= set(b.moves(board))


def test_independent_evaluator_separates_immediate_tactics_from_perfect_play():
    perfect = b.audit(b.best)
    assert perfect["worst_first"] == perfect["worst_second"] == 0
    assert perfect["regret"] == perfect["blunder"] == 0
    rule = b.audit(b.tactic)
    assert 0 < rule["regret"] < b.audit(b.moves)["regret"]
    assert rule["worst_second"] < 0
    with pytest.raises(ValueError):
        b.audit(lambda s: (1, 1))
    assert b.verify_bounds(ReplyBounds([])) == {
        "transitions": 16167, "resolved": 0., "mean_width": 2., "nonloss_covered": 0.}
