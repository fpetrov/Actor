"""Do not conflate a plan, a complete start, an archived match and a pilot."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import test_vigil_audit as audit
import vigil_overview as dashboard


def test_schedules_take_only_fixed_panels(tmp_path):
    folder = tmp_path / "schedules"
    folder.mkdir()
    dashboard.files.save(folder / "one.json", audit.controls.plan().model_dump())
    dashboard.files.save(folder / "tasks.json", {"study": "offline"})
    assert dashboard.schedules(folder) == {"one": audit.controls.plan()}
    (folder / "other.json").symlink_to(folder / "one.json")
    with pytest.raises(ValueError):
        dashboard.schedules(folder)


def test_published_active_and_planned_contribute_once(tmp_path, monkeypatch, capsys):
    audit.prepare(tmp_path)
    (tmp_path / "2-open").rename(tmp_path / "waiting")
    (tmp_path / "2-private/manifest.json").rename(tmp_path / "pending.json")
    a = audit.controls.plan()
    b = audit.controls.plan(seeds=[10, 11, 12])
    c = audit.controls.plan(seeds=[101, 102])
    plans = dict(earlier=b, current=a, next=c)
    monkeypatch.setattr(dashboard, "overview", lambda active: dashboard.count(plans, {"earlier": b}, active))
    args = ["--active", "current", str(tmp_path)]
    assert dashboard.main(args + ["--json"]) == 0
    text = capsys.readouterr().out
    report = json.loads(text)
    assert report["totals"] == dict(rooms=14, blocks=7, archived=6, checked=8, complete_blocks=4,
                                    unsealed=1, pending=5, guests_checked=16, errors=0)
    assert report["panels"]["current"]["archived"] == 0
    assert dashboard.main(args) == 0
    assert "Total" in capsys.readouterr().out
    (tmp_path / "1-private/manifest.json").write_text("unreadable-private-value")
    assert dashboard.main(args + ["--json"]) == 1
    text += capsys.readouterr().out
    for value in (str(tmp_path), "unreadable-private-value", "fingerprint", "private", "secret-code",
                  "winner", "village", "Pilot", "cursed"):
        assert value not in text
    for invalid in (args + args, ["--active", "earlier", str(tmp_path)], ["--active", "missing", str(tmp_path)]):
        assert dashboard.main(invalid) == 2
        logs = capsys.readouterr()
        assert not logs.out and str(tmp_path) not in logs.err


def test_do_not_match_the_same_trial_twice():
    a = audit.controls.plan()
    with pytest.raises(ValueError):
        dashboard.count({"alpha": a, "beta": a}, {}, {})
    with pytest.raises(ValueError):
        dashboard.count({"alpha": a}, {"alpha": audit.controls.plan(seeds=[2,3])}, {})


def test_registered_inventory_and_plan_agree(monkeypatch, tmp_path):
    a = audit.controls.plan()
    monkeypatch.setattr(dashboard.vigil_results, "DOCS", tmp_path)
    monkeypatch.setattr(dashboard.vigil_results, "PLANS", tmp_path)
    dashboard.files.save(tmp_path / "alpha.json", a.model_dump())
    dashboard.files.save(tmp_path / "evidence.json", {"panels": {"alpha": {}}})
    folder = tmp_path / "results" / "vigil-alpha"
    folder.mkdir(parents=True)
    dashboard.files.save(folder / "config.json", {"panel": a.model_dump()})
    monkeypatch.setattr(dashboard.verify_research, "verify", lambda docs: dict(games=4))
    assert dashboard.overview({})["totals"]["guests_checked"] == 8
    monkeypatch.setattr(dashboard.verify_research, "verify", lambda docs: dict(games=0))
    with pytest.raises(ValueError, match="changed"):
        dashboard.overview({})
