"""Fail the build script on a runtime exception even after a recorded success."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import json

import pytest


spec = spec_from_file_location("verify_vigil", Path(__file__).parents[1] / "verify-vigil.py")
verify = module_from_spec(spec)
spec.loader.exec_module(verify)


def test_measurements_preserve_instrument_and_scale_without_log_details():
    errors, meters = verify.diagnostics([
        "VIGIL_LABELS frames=512 visible=2048 p50us=43.4 allocated=0",
        "VIGIL_SOUND Talk setupMs=4.3 radius=1010",
        "VIGIL_WIRE step=client1 lines=8 maxBytes=2000 allocEvents=106 p99us=21.2",
        "VIGIL_ALLOC objects=8 bytesAtLeast=32768 monoDelta=0 events=8 empty=0",
        "VIGIL_PRIMITIVE singles=128 stock=128 optimized=0",
        "VIGIL_TRAVEL legs=151 stalled=0",
        "VIGIL_VOICE_FRAME from-local-output-path.png",
        "namespace.EngineException: hidden details",
        "System.Data.TypeException: hidden details",
        "at System.ThrowAnotherException()"])
    assert errors == [8, 9]
    assert len(meters) == 6 and meters[1]["mode"] == "Talk"
    assert meters[2] == {"test": "VIGIL_WIRE", "step": "client1", "lines": 8, "maxBytes": 2000,
                         "allocEvents": 106, "p99us": 21.2}
    assert meters[3]["events"] == 8 and meters[0]["allocated"] == meters[4]["optimized"] == 0
    assert "hidden" not in json.dumps(meters)


@pytest.mark.parametrize("error", ["", "NullReferenceException: view", "ArgumentOutOfRangeException: index",
                                    "Assertion failed on expression", "Fatal error: runtime"])
def test_exception_cannot_hide_behind_a_successful_exit(monkeypatch, tmp_path, error):
    def play(*args, **kwargs):
        assert "-disableaudio" in args[0]
        (tmp_path / "online").mkdir()
        (tmp_path / "online" / "checks.txt").write_text("one\n")
        (tmp_path / "online.log").write_text(f"FORD_GUILD_CHECK one\n{error}\nVIGIL_WIRE step=stock8 n=128\n")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(verify.subprocess, "run", play)
    output = verify.run(tmp_path / "stub", tmp_path / "project", tmp_path, "online", 7)
    assert output["passed"] is (not error) and output["checks"] == 1
    assert output["exception_lines"] == ([2] if error else [])
    assert json.loads((tmp_path / "online-metrics.json").read_text())[0]["n"] == 128


def test_fresh_project_only_gets_disposable_search_settings(monkeypatch, tmp_path):
    source, trial = tmp_path / "source", tmp_path / "trial"
    for folder in ("Assets", "Packages", "ProjectSettings", "UserSettings"):
        (source / "Agents Arena" / folder).mkdir(parents=True)
    for folder in ("packages", "generated", "shared"):
        (source / folder).mkdir()
    value = source / "Agents Arena" / "UserSettings" / "Search.index"
    value.write_text("private custom preferences")
    monkeypatch.setattr(verify, "ROOT", source)
    index = verify.prepare(trial) / "UserSettings" / "Search.index"
    assert json.loads(index.read_text())["roots"] == ["Assets", "Packages"]
    assert value.read_text() == "private custom preferences"


@pytest.mark.parametrize("file,ack,seed,stuck", [(False, True, 13, 0), (True, False, 13, 0),
                                               (True, True, 22, 0), (True, True, 13, 1), (True, True, 13, 0)])
def test_travel_export_needs_complete_routes_and_the_right_seed(monkeypatch, tmp_path, file, ack, seed, stuck):
    def play(command, **kwargs):
        assert command[-3:] == ["-vigilTransit", "-vigilTransitSeed", "13"]
        out = tmp_path / "jobs"
        out.mkdir()
        (out / "checks.txt").write_text("one\n")
        if file:
            (out / "transit.json").write_text("{}")
        extra = f"VIGIL_TRANSIT points=8 legs=64 stalled={stuck} unresolved=0 seed={seed}\n" if ack else ""
        (tmp_path / "jobs.log").write_text("FORD_GUILD_CHECK one\n" + extra)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(verify.subprocess, "run", play)
    status = verify.run(tmp_path / "unity", tmp_path, tmp_path, "jobs", 7, transit=True, transit_seed=13)
    assert status["passed"] is (file and ack and seed == 13 and not stuck)
