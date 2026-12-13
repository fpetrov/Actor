"""Publication still requires complete scores and the independent process audit."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_progress as status
import test_vigil_audit as audit


def test_snapshot_allows_unstarted_and_unsealed_rooms_without_printing_sensitive_data(tmp_path, capsys):
    audit.prepare(tmp_path)
    plan = tmp_path / "chosen.json"
    status.files.save(plan, audit.controls.plan().model_dump())
    cli = ["--root", str(tmp_path), "--config", str(plan), "--shards", "2"]
    assert status.main(cli + ["--json"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["complete_blocks"] == first["blocks"] == 2
    assert first["checks"] == {"checked": 4}
    (tmp_path / "1-open").rename(tmp_path / "waiting")
    (tmp_path / "2-private/manifest.json").rename(tmp_path / "pending.json")
    assert status.main(cli) == 0
    text = capsys.readouterr().out
    assert "Checked rooms 2/4" in text and "complete starts 0/2" in text and "unsealed" in text
    assert status.main(cli + ["--json"]) == 0
    snap = json.loads(capsys.readouterr().out)
    assert snap["shards"] == [{"checked": 1, "pending": 1}, {"unsealed": 1, "checked": 1}]
    assert snap["attention"] == [{"seed": 2, "arm": "private", "state": "unsealed", "shard": 1}]
    assert all(what not in text + str(snap) for what in (
        "secret-code", "PrivateOnly", str(tmp_path), "fingerprint", "winner", "village"))


@pytest.mark.parametrize("problem", ["native_error", "invalid", "alias", "manifest_alias"])
def test_corrupt_or_aliased_room_fails_without_leaking_diagnostics(tmp_path, capsys, problem):
    audit.prepare(tmp_path)
    plan = tmp_path / "chosen.json"
    status.files.save(plan, audit.controls.plan().model_dump())
    path = tmp_path / "1-open"
    if problem == "native_error":
        (path / "room-1/seat-1.log").write_text("NullReferenceException: PrivateOnly")
    elif problem == "invalid":
        (path / "private-1.json").write_text("PrivateOnly")
    else:
        source = path / "manifest.json" if problem == "manifest_alias" else path
        backup = source.rename(tmp_path / "PrivateOnly")
        source.symlink_to(backup, target_is_directory=backup.is_dir())
    assert status.main(["--root", str(tmp_path), "--config", str(plan), "--json"]) == 1
    output = capsys.readouterr()
    assert not output.err and "PrivateOnly" not in output.out
    assert json.loads(output.out)["checks"] == {
        "checked": 3, ("native_error" if problem == "native_error" else "invalid"): 1}


@pytest.mark.parametrize("level", ["starts_differ", "sources_differ"])
def test_divergence_is_never_resolved_by_taking_the_first_available_result(tmp_path, monkeypatch, level):
    audit.prepare(tmp_path)
    def read(path, seed, arm, expected):
        source = "b" if level == "sources_differ" and seed == 2 else "a"
        setup = "other" if level == "starts_differ" and arm == "open" and seed == 2 else str(seed)
        return "checked", (source, setup)
    monkeypatch.setattr(status, "room_state", read)
    snapshot = status.inspect(tmp_path, audit.controls.plan(), 1)
    assert snapshot["checks"][level] == (4 if level == "sources_differ" else 2)
    assert snapshot["complete_blocks"] == int(level == "starts_differ")


def test_mismatched_plan_and_invalid_shard_count_are_distinct_from_an_interrupted_room(tmp_path, capsys):
    audit.prepare(tmp_path)
    plan = tmp_path / "chosen.json"
    status.files.save(plan, audit.controls.plan(seeds=[1, 3]).model_dump())
    assert status.main(["--root", str(tmp_path), "--config", str(plan)]) == 2
    assert str(tmp_path) not in capsys.readouterr().err
    with pytest.raises(ValueError):
        status.inspect(tmp_path, audit.controls.plan(), 3)


def pilot(root, change=None):
    files = status.files
    config = audit.controls.plan().settings(1, "open", {"assembly": "b", "executable": "a"})
    config["seeds"] = [1, 1] if change == "duplicate" else [1, 2]
    run = files.Run(root, config)
    matches = []
    for seed in (1, 2):
        players = list(audit.controls.samples())
        match = dict(seed=seed, fingerprint=str(seed), winner="village", **status.conversations.grade(players))
        if change == "score" and seed == 2:
            match["counts"]["games"] += 1
        files.save(root / f"match-{seed}.json", match)
        files.save(root / f"private-{seed}.json", players)
        matches.append(match)
        folder = root / f"room-{seed}"
        folder.mkdir()
        (folder / "secret-code.log").write_text("VIGIL_STUDY seeded-v1\nVIGIL_CHANNELS 3\nPrivateOnly\n")
        for n in (1, 2):
            (folder / f"seat-{n}.log").write_text("PrivateOnly\n")
    report = dict(study=config["study"], config_sha256=run.config, **status.conversations.summary(matches))
    if change == "totals":
        report["counts"]["games"] += 1
    run.finish(report, [status])


def test_pilot_grades_each_start_and_all_logs_without_reporting_play(tmp_path, capsys):
    folder = tmp_path / "batch"
    pilot(folder)
    assert status.main(["--root", str(folder), "--batch", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == dict(study="vigil.batch_check.v1", rooms=2, guests=4)
    with pytest.raises(SystemExit):
        status.main(["--root", str(folder), "--batch", "--shards", "2"])


@pytest.mark.parametrize("change", ["totals", "duplicate", "score", "room", "exception", "missing", "channels",
                                    "shared_log"])
def test_pilot_fails_closed_including_the_last_guest(tmp_path, capsys, change):
    folder = tmp_path / "PrivateOnly"
    pilot(folder, change)
    if change == "room":
        (folder / "room-3").mkdir()
    if change == "exception":
        (folder / "room-2/seat-2.log").write_text("Error: PrivateOnly")
    if change == "missing":
        (folder / "private-2.json").rename(folder / "hidden")
    if change == "shared_log":
        guest = folder / "room-2/seat-1.log"
        guest.rename(folder / "separate")
        guest.hardlink_to(folder / "room-1/seat-1.log")
    if change == "channels":
        (folder / "room-2/secret-code.log").write_text("VIGIL_STUDY seeded-v1\nVIGIL_CHANNELS 7\n")
    assert status.main(["--root", str(folder), "--batch"]) == 2
    out = capsys.readouterr()
    assert not out.out and "PrivateOnly" not in out.err and "secret-code" not in out.err


def test_lobby_attempts_are_verified_once_and_never_count_as_games(tmp_path, monkeypatch, capsys):
    base = audit.controls.plan(lobby_retries=1)
    monkeypatch.setattr(audit.controls, "plan", lambda: base)
    finish = status.files.Run.finish

    def with_lobby(self, *args, **kwargs):
        if self.path.name in {"1-open", "1-private", "2-open", "2-private"}:
            seed = int(self.path.name.split("-")[0])
            attempts = []
            if self.path.name == "1-open":
                failed = self.path / "interrupted-1-1"
                logs = failed / "logs"
                logs.mkdir(parents=True)
                (logs / "broker.log").touch()
                (logs / "authority-101.log").write_text("PrivateOnly")
                (logs / "seat-1.log").write_text("PrivateOnly")
                digest = audit.controls.vm.vigil_social.failed_logs(logs, 2)
                record = dict(guest=2, status=-13, stage="bridge connection", logs=digest)
                status.files.save(failed / "attempt.json", record)
                attempts.append(record)
            status.files.save(self.path / f"lobby-{seed}.json", attempts)
        return finish(self, *args, **kwargs)

    monkeypatch.setattr(status.files.Run, "finish", with_lobby)
    scores = audit.prepare(tmp_path)
    path = tmp_path / "chosen.json"
    status.files.save(path, base.model_dump())
    snapshot = status.inspect(tmp_path, base, 2)
    assert snapshot["lobby_restarts"] == 1 and snapshot["checks"] == {"checked": 4}
    cli = ["--root", str(tmp_path), "--config", str(path)]
    assert status.main(cli) == 0
    first = capsys.readouterr().out
    assert "repeated lobby starts 1" in first and "PrivateOnly" not in first
    batch_cli = ["--root", str(tmp_path / "1-open"), "--batch", "--json"]
    assert status.main(batch_cli) == 0
    assert json.loads(capsys.readouterr().out) == dict(study="vigil.batch_check.v1", rooms=1, guests=2,
                                                        lobby_restarts=1)
    audit.logcheck.audit(tmp_path, tmp_path / "original", scores=scores)
    (tmp_path / "1-open/interrupted-1-1/logs/seat-1.log").write_text("changed")
    assert status.main(cli + ["--json"]) == 1
    assert json.loads(capsys.readouterr().out)["checks"] == {"checked": 3, "invalid": 1}
    with pytest.raises(ValueError, match="failure record"):
        audit.logcheck.audit(tmp_path, tmp_path / "changed", scores=scores)
    assert status.main(batch_cli) == 2
