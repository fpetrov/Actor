import json

import pytest

from actor_autonomy.learning import RivalTurn
from actor_research import artifacts, board, duel, stats


CONFIG = dict(study="duel.v1", train_starts=[200], checkpoints=[4],
              test_start=5, test_count=1, draws=100)


@pytest.mark.parametrize("bad", [
    {"train_starts": [200, 207]}, {"test_start": 205}, {"draws": 99}, {"train_starts": []},
    {"checkpoints": [4, 4]}, {"checkpoints": [1]}, {"checkpoints": [0, 10]},
    {"checkpoints": [8192], "train_starts": [0, 20000, 60000], "test_start": 99999, "test_count": 512},
    {"study": "other"},
])
def test_study_rejects_overlap_and_runaway_sweeps(bad):
    with pytest.raises(ValueError):
        duel.Config.model_validate({**CONFIG, **bad})


@pytest.mark.parametrize("path,score", [("04823", 1), ("03142", 0), ("031428", 1), ("00142", 1), ("0abc8", -1)])
def test_incomplete_extra_or_inconsistent_play_is_rejected(path, score):
    with pytest.raises(ValueError):
        duel.replay({"moves": path, "first": score})


def test_replay_perspective_and_known_opponent():
    row = {"moves": "03142", "first": 1}
    assert duel.replay(row, "random", 1) == -1
    assert duel.replay(row, "random", 0) == 1
    with pytest.raises(ValueError, match="Opponent"):
        duel.replay(row, "tactic", 0)


async def test_distinct_perspectives_from_real_seat_feedback():
    ttt = pytest.importorskip("pettingzoo.classic.tictactoe_v3")
    turns = await duel.play(ttt.env, 6, (board.best, board.best))
    assert len(turns) == 9 and duel.replay(duel.trace(turns)) == 0
    rival = list(duel.samples(turns))
    regular = list(duel.samples(turns, rival=False))
    assert all(isinstance(x, RivalTurn) for x in rival[:-1])
    assert [x.status for x in regular[-2:]] == ["terminated", "terminated"]
    assert rival[0].next_key == rival[1].key and regular[0].next_key == regular[2].key
    assert rival[-1].outcome == 0


async def test_replay_requires_complete_paired_design(tmp_path):
    pytest.importorskip("pettingzoo.classic.tictactoe_v3")
    folder = tmp_path / "study"
    results = await duel.execute(CONFIG, folder)
    assert results["games"] == 68 and artifacts.verify(folder)["spec"] == "actor.study.v1"
    cfg = duel.Config.model_validate(CONFIG)
    assert stats.rounded(duel.rescore(folder, cfg)) == artifacts.read_json(folder / "report.json")["held_out"]
    file = folder / "matches.jsonl"
    lines = file.read_text().splitlines(keepends=True)
    assert len(lines) == 60
    row = json.loads(lines[0])
    file.write_text(artifacts.canonical(dict(row, seat=1)) + "\n" + "".join(lines[1:]))
    with pytest.raises(ValueError, match="block"):
        duel.rescore(folder, cfg)
    file.write_text("".join(lines[:-1]))
    with pytest.raises(ValueError, match="Truncated"):
        duel.rescore(folder, cfg)
    file.write_text("".join(lines) * 2)
    with pytest.raises(ValueError, match="Extra"):
        duel.rescore(folder, cfg)
