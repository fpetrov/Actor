import json
from pathlib import Path

import pytest

from actor_research import artifacts, competition, stats
from actor_research.cli import main
from actor_research.racing import AdaptiveRoute
from actor_research.relay import Map, Relay


def tiny():
    return {"study": "relay.v1", "train": {"start": 1, "count": 4},
            "test": {"start": 10, "count": 2}, "validation": {"start": 20, "count": 1},
            "conditions": ["normal"], "checkpoints": [2, 4], "draws": 100}


def test_shift_adaptation_makes_owner_local_updates_only():
    route = AdaptiveRoute()
    r = Relay(Map(8, forecast="calm"))
    r.step({i: "take.bread" for i in r.ready})
    assert route(r.observe(0)) == "express"
    assert route.prior == [1/3] * 3
    with pytest.raises(ValueError):
        route(r.observe(1))
    r.step({i: "express" for i in r.ready})
    assert route(r.observe(0)) == "collect"
    assert route.prior[2] > 1/3 and sum(route.prior) == pytest.approx(1.)


def test_blocks_resample_seeds_once_not_players_or_roles():
    a = stats.blocks([(1, 1.), (2, 1.), (1, 0.)])
    b = {1: 0., 2: .5}
    assert stats.paired(a, b) == {"blocks": 2, "delta": .5, "ci95": [.5, .5]}
    assert stats.paired({1: -1.}, {1: 1.})["ci95"] is None
    assert stats.quantile([], .5) is None and stats.quantile([3, 2, 5, 4], .5) == 3.5
    with pytest.raises(ValueError):
        stats.paired(a, {1: .5})
    with pytest.raises(ValueError):
        stats.blocks([(1, float("nan"))])


@pytest.mark.parametrize("override", [
    {"test": {"start": 2, "count": 8}}, {"conditions": ["normal", "normal"]},
    {"checkpoints": [1, 3]}, {"opponent": "exec"}, {"draws": 2},
    {"train": {"start": True, "count": 3}}, {"unknown": True},
])
def test_rejects_invalid_studies_before_start(tmp_path, override):
    with pytest.raises(ValueError):
        competition.execute({**tiny(), **override}, tmp_path / "result")
    assert not (tmp_path / "result").exists()


def test_versioned_runs_have_replayable_results_and_detect_damage(tmp_path):
    src = tmp_path / "config.json"
    artifacts.save(src, tiny())
    a, b = tmp_path / "a", tmp_path / "b"
    main(["relay", "--config", str(src), "--output", str(a)])
    report = competition.execute(tiny(), b)
    main(["verify", str(a)])
    assert artifacts.read_json(a / "report.json") == report
    for name in ("matches.jsonl", "weights.json", "config.json", "report.json"):
        assert artifacts.checksum(a / name) == artifacts.checksum(b / name)
    rows = [json.loads(line) for line in (a / "matches.jsonl").read_text().splitlines()]
    assert len(rows) == 2 * 2 * len(report["conditions"]["normal"]["arms"])
    assert {r["seed"] for r in rows} == {10, 11}
    assert rows[0]["actions"] and rows[0]["points"] == rows[1]["points"]
    assert report["conditions"]["normal"]["arms"]["weather"]["points"] == .5
    with pytest.raises(FileExistsError):
        competition.execute(tiny(), a)
    (a / "report.json").write_text("{}")
    with pytest.raises(ValueError):
        artifacts.verify(a)
    src.write_text('{"test":1,"test":42}')
    with pytest.raises(ValueError):
        artifacts.read_json(src)
    with pytest.raises(ValueError):
        artifacts.read_json(src, 1)


def test_shipped_config_is_a_bounded_registered_study():
    doc = Path(__file__).resolve().parents[2] / "experiments/relay/v1.json"
    assert competition.Config.model_validate(artifacts.read_json(doc)).test.count == 192
