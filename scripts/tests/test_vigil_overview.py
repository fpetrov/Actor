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
    monkeypatch.setattr(dashboard, "overview", lambda active, **_: dashboard.count(plans, {"earlier": b}, active))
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


def acceptance_files(root, groups):
    from dataclasses import asdict
    from vigil_checks import GROUPS

    records = {}
    for group in groups:
        label = "vigil-checks-" + group
        records[label] = {"status": "field"}
        folder = root / label
        folder.mkdir()
        cases = {name: asdict(case) for name, case in GROUPS[group].items()}
        cfg = dict(study="vigil.checks.v1", cases=cases, group=group, build={"assembly": "common"},
                   runner="runner", source="source", seconds=340)
        if group in ("play", "shared"):
            cfg["table"] = "common_table"
        if group in ("local", "shared"):
            cfg["weights"] = "common_model"
        dashboard.files.save(folder / "config.json", cfg)
        dashboard.files.save(folder / "report.json", dict(
            rooms=len(cases), guests=sum(x["seats"] for x in cases.values()), affected_rooms=0,
            checks={name: {"note": "private-test-value"} for name in cases},
            logs_sha256=dashboard.files.digest(group)))
    return {"archives": records}


def test_installed_coverage_keeps_rooms_and_seats_apart(tmp_path):
    from vigil_checks import GROUPS

    registry = acceptance_files(tmp_path, GROUPS)
    full = dashboard.installed(tmp_path, registry)
    assert full["totals"] == dict(rooms=38, archived=38, guests=164, guests_archived=164)
    assert "private-test-value" not in json.dumps(full)
    del registry["archives"]["vigil-checks-shared"]
    partial = dashboard.installed(tmp_path, registry)
    assert partial["totals"] == dict(rooms=38, archived=35, guests=164, guests_archived=148)
    assert partial["groups"]["shared"]["archived"] == 0
    registry["archives"]["vigil-checks-fake"] = {"status": "field"}
    with pytest.raises(ValueError, match="Unknown"):
        dashboard.installed(tmp_path, registry)


@pytest.mark.parametrize("target,key,value", [
    ("config", "cases", {}), ("config", "group", "travel"), ("config", "runner", "other"),
    ("config", "build", {"assembly": "other"}), ("config", "source", "other"),
    ("config", "seconds", 339), ("config", "table", "other"), ("config", "weights", "other"),
    ("report", "guests", 15), ("report", "rooms", 2), ("report", "affected_rooms", 1),
    ("report", "checks", {}), ("report", "logs_sha256", dashboard.files.digest("local")),
])
def test_never_pool_incompatible_checks(tmp_path, target, key, value):
    registry = acceptance_files(tmp_path, ["shared", "local", "play"])
    file = tmp_path / "vigil-checks-shared" / (target + ".json")
    data = dashboard.files.read_json(file)
    data[key] = value
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        dashboard.installed(tmp_path, registry)


def test_require_complete_needs_archives_not_just_collected_rooms(monkeypatch, tmp_path, capsys):
    from vigil_checks import GROUPS
    from vigil_practice import CASES

    registry = acceptance_files(tmp_path, GROUPS)
    home = tmp_path / "vigil-practice"
    home.mkdir()
    dashboard.files.save(home / "config.json", dict(study="vigil.practice.v1", seats=4, cases=CASES))
    p = audit.controls.plan()
    complete = dashboard.count({"one": p}, {"one": p}, {})

    def overview(active, *, with_checks):
        if with_checks:
            return dict(complete, study="vigil.overview.v3", acceptance=dashboard.installed(tmp_path, registry),
                        practice=dashboard.practice(tmp_path, registry))
        return complete

    monkeypatch.setattr(dashboard, "overview", overview)
    assert dashboard.main(["--json"]) == 0
    assert "acceptance" not in json.loads(capsys.readouterr().out)
    assert dashboard.main(["--require-complete", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["practice"]["archived"] == 0
    registry["archives"]["vigil-practice"] = {"status": "field"}
    assert dashboard.main(["--require-complete", "--json"]) == 0
    output = capsys.readouterr().out
    assert "private-test-value" not in output
    assert json.loads(output)["acceptance"]["totals"]["archived"] == 38
    assert json.loads(output)["practice"] == dict(rooms=27, guests=108, archived=27, guests_archived=108)
    complete["totals"]["archived"] -= 1
    assert dashboard.main(["--require-complete"]) == 1
    assert "Installed client" in capsys.readouterr().out
    complete["totals"]["archived"] += 1
    del registry["archives"]["vigil-checks-travel"]
    assert dashboard.main(["--with-checks"]) == 0
    assert dashboard.main(["--require-complete"]) == 1
    registry["archives"]["vigil-checks-controls"]["status"] = "withdrawn"
    assert dashboard.main(["--require-complete"]) == 2
    assert "private-test-value" not in str(capsys.readouterr())


def test_reject_home_game_on_another_schedule_even_with_matching_totals(tmp_path):
    from vigil_practice import CASES
    folder = tmp_path / "vigil-practice"
    folder.mkdir()
    files = dict(CASES)
    files["sight-invited"] = files["sight-near"]
    dashboard.files.save(folder / "config.json", dict(study="vigil.practice.v1", cases=files, seats=4))
    with pytest.raises(ValueError):
        dashboard.practice(tmp_path, {"archives": {"vigil-practice": {"status": "field"}}})
