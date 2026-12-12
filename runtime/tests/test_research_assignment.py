from pathlib import Path

import pytest

from actor_research import assignment as bench, artifacts
from actor_vigil.triage import Point, select, choices

CONFIG = Path(__file__).resolve().parents[2] / "experiments/allocation/v1.json"


def test_each_observer_chooses_from_local_neighbours_only():
    me, busy, far = Point(1, 0, 0), Point(2, 10, 0), Point(3, 200, 0)
    patients = (Point(4, 10, 5), Point(5, -18, 0), Point(6, 194, 0))
    signals, seen = bench.project(me, [me, busy, far], patients, 100)
    assert signals == (busy,) and seen == patients[:2]
    assert select(me, signals, seen, radius=100) == 5
    assert select(me, signals, seen, radius=100, prefer="nearest") == 4
    assert select(me, (), seen, radius=100) == 4
    assert not select(me, signals, (), radius=100)
    assert not select(me, signals, [patients[-1]], radius=100)
    with pytest.raises(ValueError):
        choices([me], [me], radius=10, prefer="latest")
    with pytest.raises(ValueError):
        choices([me], patients, radius=-10, prefer="total")


def test_a_distant_worker_and_a_missing_bid_cannot_consume_a_visible_task():
    work = (Point(10, 0, 1), Point(11, 5, 0))
    patients = (Point(12, 2, 0), Point(13, -4, 0))
    assert choices(work, patients, radius=6, prefer="total") == {10: 13, 11: 12}
    assert choices(work, patients, radius=6, prefer="greedy") == {10: 12}
    assert select(work[1], (work[0],), patients[:1], radius=6, prefer="total") == 0


def test_replay_first_arrivals_and_costs_including_empty_scenes(tmp_path):
    cfg = dict(artifacts.read_json(CONFIG), count=16, span=1024, radius=1, inactive=1., coverage=0.)
    for name in ("a", "b"):
        bench.execute(cfg, tmp_path / name)
        artifacts.verify(tmp_path / name)
    for name in ("config.json", "report.json", "blocks.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    views = artifacts.read_json(tmp_path / "a/report.json")["views"]
    full = views["complete"]
    assert full["total"]["covered"] == full["latest"]["covered"] == full["maximum"]
    assert full["total"]["total"] <= full["latest"]["total"]
    assert full["latest"]["last"] <= full["total"]["last"]
    assert views["unreliable"]["maximum"] == 0
    with pytest.raises(ValueError):
        bench.execute(dict(cfg, count=5000), tmp_path / "invalid")
