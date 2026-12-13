import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import replay_research as runner


def test_select_only_offline_inputs_and_fixed_commands(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(runner, "execute", lambda dst, cases: calls.extend(cases))
    runner.main(["--output", str(tmp_path / "first"), "--group", "all"])
    assert len({case.name for case in calls}) == len(calls) >= 21
    for case in calls:
        assert not {"--local", "--allow-remote", "--player", "--weights"} & set(case.command)
        manifest = runner.artifacts.verify(runner.RESULTS / case.name)
        assert set(case.include) <= manifest["files_sha256"].keys() | manifest["omitted_sha256"].keys()
        if case.name in {"vigil-footprint-morning", "vigil-footprint-council"}:
            assert case.group == "render"
            assert case.command == (ROOT / "scripts/vigil_footprint.py", "--replay", runner.RESULTS / case.name)
            assert case.include == ("blocks.json",)
        elif case.group == "render":
            assert case.name in {"vigil-frames-before", "vigil-frames"}
            assert case.command == (ROOT / "scripts/vigil_frames.py", "replay", "--path", runner.RESULTS / case.name)
            assert case.include == ("frames.json",)
        if case.group in ("language", "witnesses"):
            if "--replay" in case.command:
                i = case.command.index("--replay")
                assert case.command[i+1] == runner.RESULTS / case.name
            elif case.name == "vigil-reword-score":
                assert case.command[:2] == (ROOT / "scripts/vigil_reword.py", "score")
            elif case.name == "vigil-turns":
                assert case.command == (ROOT / "scripts/vigil_group_turns.py", "--study", "--repeats", "1")
                assert not case.include
            elif case.name == "vigil-greetings":
                assert case.command == (ROOT / "scripts/vigil_greeting_check.py",)
                assert not case.include
            elif case.name == "vigil-turns-timing":
                assert case.command == (ROOT / "scripts/vigil_group_turns.py", "--study",
                                        "--client-timing", "--repeats", "1")
                assert not case.include
            else:
                assert case.name.startswith(("vigil-claims-", "vigil-expression-"))
                source = "vigil_expression" if case.name.startswith("vigil-expression-") else "vigil_claims"
                assert case.command == (ROOT / f"scripts/{source}.py", "replay", "--path", runner.RESULTS / case.name)
    calls.clear()
    runner.main(["--output", str(tmp_path / "second")])
    assert {case.group for case in calls} == {"core", "language"}
    assert {"vigil-turns", "vigil-turns-timing"} <= {case.name for case in calls}


def test_regenerate_memory_capture_without_a_player_or_running_processes(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(str(ROOT / x) for x in ("runtime", "generated/python")))
    monkeypatch.chdir(tmp_path)
    name = "vigil-footprint-morning"
    runner.main(["--only", name, "--output", "match"])
    runner.artifacts.match(runner.RESULTS / name, Path("match") / name, include=("blocks.json",))


def test_regenerate_one_saved_language_measurement_from_another_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(str(ROOT / x) for x in ("runtime", "generated/python")))
    monkeypatch.chdir(tmp_path)
    runner.main(["--only", "vigil-reword-score", "--output", "match"])
    out = Path("match/vigil-reword-score")
    assert runner.artifacts.match(runner.RESULTS / out.name, out) == 2
    with pytest.raises(FileExistsError):
        runner.main(["--only", "vigil-reword-score", "--output", "match"])


def test_a_failed_replay_cannot_silently_remove_a_condition(tmp_path, monkeypatch):
    ran = []

    def fail(command, *, env, check, timeout):
        assert env["HF_HUB_OFFLINE"] == "1" and check and timeout > 0
        ran.append(command[-1].name)
        raise runner.subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(runner.subprocess, "run", fail)
    with pytest.raises(SystemExit, match="duel-v1, frontier-v1, simultaneous-v1"):
        runner.main(["--group", "pettingzoo", "--output", str(tmp_path / "result")])
    assert ran == ["duel-v1", "frontier-v1", "simultaneous-v1"]
