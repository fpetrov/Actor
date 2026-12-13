"""Process identifiers never leave the in-memory overlap calculation."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_footprint as study


@pytest.mark.parametrize("text,centis", [
    ("0:01.56", 156), ("10:13", 61300), ("1:23:45", 502500), ("2-13:14:15", 22045500),
])
def test_darwin_process_time(text, centis):
    assert study.seconds(text) == centis


def test_only_the_intended_build():
    path = Path("/My Game.app/MacOS/Vigil")
    lines = ["2345 00:01 0:01.02 420000 /My Game.app/MacOS/Vigil",
             "2346 00:10 0:01.02 430000 /Other Game.app/MacOS/Vigil"]
    assert study.match_lines(lines, path) == {"2345": [1, 102, 420000]}
    with pytest.raises(ValueError):
        study.match_lines(lines + lines, path)


def config():
    return dict(study=study.SPEC, intervals=5, interval_s=2, build={})


def timeline():
    return [[100 + 2000*i, [[0, 4 + 2*i, i*150, 120], [1, 2*i, i*50, 50]] if i < 3
             else [[1, 2*i, i*50, 50], [2, 2*i-6, 10, 5]]] for i in range(6)]


def test_only_overlapping_process_time_is_attributed():
    r = study.summary(config(), timeline())
    assert r["common_cpu_cs"] == 550 and r["mean_cores"] == .55
    assert r["observed_process_ms"] == 18000
    assert (r["seen"], r["throughout"], r["departed"], r["active"]) == (3, 1, 1, {"2": 6})
    assert r["rss_kib_peak"] == 170 and r["rss_kib_median"] == 55


@pytest.mark.parametrize("change", [
    lambda rows: rows.pop(), lambda rows: rows[1].__setitem__(0, 5000),
    lambda rows: rows[1][1][0].__setitem__(1, 200), lambda rows: rows[4][1][0].__setitem__(0, 0),
    lambda rows: rows[2][1][1].__setitem__(3, True), lambda rows: rows[3][1][0].__setitem__(2, 1),
    lambda rows: rows[1][1].append(rows[1][1][0]), lambda rows: rows[0][1][0].__setitem__(0, 19437)
])
def test_reject_gaps_and_ambiguous_counters(change):
    rows = timeline()
    change(rows)
    with pytest.raises(ValueError):
        study.summary(config(), rows)


def test_reused_process_number_gets_a_fresh_slot(monkeypatch):
    readings = iter([{"123456": [4, 8, 40]}, {}, {"123456": [0, 0, 15]}])
    monkeypatch.setattr(study, "sample", lambda p: next(readings))
    now = [0.]
    monkeypatch.setattr(study.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(study.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    out = study.capture(Path("/Vigil"), 2)
    assert "123456" not in json.dumps(out)
    assert out == [[0, [[0,4,8,40]]], [2000, []], [4000, [[1,0,0,15]]]]


def test_replay_never_calls_the_operating_system(tmp_path, monkeypatch):
    old = study.artifacts.Run(tmp_path / "a", config())
    study.artifacts.save(old.path / "blocks.json", timeline())
    old.finish(study.summary(config(), timeline()), [study])
    monkeypatch.setattr(study, "query", lambda *_: pytest.fail("Unexpected process read"))
    study.run(tmp_path / "b", replay=old.path)
