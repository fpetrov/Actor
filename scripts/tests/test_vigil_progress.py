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
