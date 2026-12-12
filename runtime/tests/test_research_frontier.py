import json
from pathlib import Path

import pytest

from actor_autonomy.explore import Frontier, PlannedMove
from actor_research import artifacts, board, cells, frontier


def test_published_policy_matches_all_optimal_move_sets_after_reload():
    root = Path(__file__).resolve().parents[2] / "docs/research/results/frontier-v1"
    artifacts.verify(root)
    report = artifacts.read_json(root / "report.json")
    data = artifacts.read_json(root / "moves.json")
    table = cells.CellTable.restore(data)
    assert set(data["choices"]) == {board.encode(s).key for s in board.positions()}
    assert all(table(state) == board.best(state) for state in board.positions())
    for treatments in report["fits"].values():
        final = treatments["return"]["2048"]
        assert final["policy_sha256"] == artifacts.digest(data)
        assert final["complete"] and final["edges"] == 2096


def test_distilled_policy_preserves_the_full_stabilizer_and_falls_back_uniformly():
    data = {"spec": cells.CellTable.spec, "choices": {board.EMPTY: [0, 2, 6, 8]}}
    deployed = cells.CellTable.restore(data)
    data["choices"][board.EMPTY].clear()
    assert deployed(board.EMPTY) == (0, 2, 6, 8)
    later = board.next_board(board.EMPTY, 0)
    assert deployed(later) == board.moves(later)
    with pytest.raises(ValueError):
        cells.CellTable.restore(data)
    with pytest.raises(ValueError, match="Asymmetric"):
        cells.CellTable({board.EMPTY: [0]})
    with pytest.raises(ValueError):
        cells.CellTable({"wrong": [3]})
    with pytest.raises(ValueError):
        cells.CellTable.restore({"spec": cells.CellTable.spec, "choices": {}, "script": "untrusted"})


def test_public_plan_validates_each_state_and_mask():
    opening = board.encode(board.EMPTY)
    reply = board.encode(board.next_board(board.EMPTY, 4))
    plan = (PlannedMove(opening.key, opening.legal, "act.4"),
            PlannedMove(reply.key, reply.legal, reply.legal[0]))
    policy = frontier.explorer(Frontier(), "return", plan)
    assert policy(board.EMPTY) == (4,)
    with pytest.raises(ValueError, match="diverged"):
        policy(board.next_board(board.EMPTY, 1))
    with pytest.raises(ValueError, match="return"):
        frontier.explorer(Frontier(), "uniform", plan)


async def test_revisit_reaches_a_fresh_action_using_only_ordinary_game_steps(tmp_path):
    pytest.importorskip("pettingzoo.classic.tictactoe_v3")
    root = tmp_path / "run"
    report = await frontier.execute(dict(study="frontier.v1", train_starts=[2], checkpoints=[6, 32],
                                         test_start=1000, test_count=1, draws=100), root)
    assert report["training_games"] == 96 and report["evaluation_games"] == 18
    assert artifacts.verify(root)
    rows = [json.loads(line) for line in (root / "training.jsonl").read_text().splitlines()]
    assert all((a["discoveries"] > 0 and (a["plan"] > 0 or a["seed"] == 2)) for a in rows if a["arm"] == "return")
    assert all(a["plan"] == 0 for a in rows if a["arm"] != "return")
    data = artifacts.read_json(root / "moves.json")
    final = report["fits"][2]["return"][32]
    assert final["prefix"] > 0 and final["states"] == len(data["choices"])
    assert board.audit(cells.CellTable.restore(data)) == final["audit"]
