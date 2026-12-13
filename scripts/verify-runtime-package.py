#!/usr/bin/env python3
"""Verify an actual Runtime wheel outside this checkout, without Codex/Jev.

Builds from an isolated source copy, installs the wheel plus pinned test extras
in a fresh venv, then runs the copied Runtime suite outside the repository.
The default safe summary is build/milestone5-package.json. No remote model is
invoked and neither provider SDK nor authentication is needed. First run needs
network access for ordinary package dependencies.
Use --export-wheel-dir to retain exactly the verified wheel for packaging.
Use --wheel to recheck retained bytes against the checkout. With --research,
also install the local MiniLM classifier, offline model tools and PettingZoo
after proving that the basic installation works without those dependencies.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MODEL_ENV_KEYS = {"ACTOR_BRIDGE_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "TYPESAFE_API_KEY",
                  "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"}


class VerificationError(Exception):
    def __init__(self, stage, kind, returncode=None):
        self.stage, self.kind, self.returncode = stage, kind, returncode


def export_wheel(wheel: Path, directory: Path, expected_sha256: str) -> Path:
    """Publish exact verified bytes without replacing an earlier artifact."""
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != expected_sha256:
        raise VerificationError("export verified wheel", "verified_bytes_changed")
    directory.mkdir(parents=True, exist_ok=True)
    target = directory.resolve() / wheel.name
    if target.is_symlink() or target.exists() and (not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != expected_sha256):
        raise VerificationError("export verified wheel", "existing_artifact_mismatch")
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix=".actor-wheel-export-", dir=directory) as temporary:
            candidate = Path(temporary) / wheel.name
            shutil.copyfile(wheel, candidate)
            if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected_sha256:
                raise VerificationError("export verified wheel", "copied_bytes_changed")
            try:
                os.link(candidate, target)  # Atomic, exclusive publication in the same filesystem.
            except FileExistsError:
                if target.is_symlink() or not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != expected_sha256:
                    raise VerificationError("export verified wheel", "existing_artifact_mismatch") from None
    return target


def command(stage, arguments, *, cwd, env, timeout=300):
    print(f"Runtime package verification: {stage}", flush=True)
    # Capture child output for pass/fail only: pip configuration, model-like
    # fixture strings and failure tracebacks are never copied to public reports.
    process = subprocess.Popen(arguments, cwd=cwd, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, start_new_session=os.name != "nt")
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            process.terminate()
        else:
            os.killpg(process.pid, signal.SIGINT)
        try:
            process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
        raise VerificationError(stage, "deadline_exceeded") from None
    if process.returncode:
        raise VerificationError(stage, "process_failed", process.returncode)
    return output


PROBE = r'''
import importlib
import importlib.metadata as metadata
import importlib.util
import json
from pathlib import Path
import sys
from importlib import resources

prefix = Path(sys.prefix).resolve()
modules = [
    "actor_runtime.session", "actor_runtime.skills", "actor_runtime.privacy", "actor_runtime.inbox",
    "actor_standard", "actor_standard_communication", "actor_standard_communication.skills",
    "actor_agents_arena.calibration", "actor_agents_arena.cooperative_brain",
    "actor_agents_arena.investigation", "actor_agents_arena.investigation_brain", "actor_agents_arena.investigation_events",
    "actor_runtime.control", "actor_runtime.launching", "actor_runtime.knowledge_skills", "actor_runtime.telemetry",
    "actor_agents_arena.social_agent", "actor_agents_arena.social_discussion", "actor_agents_arena.social_pursuit",
    "actor_agents_arena.launcher", "actor_codex.catalog", "actor_codex.stream", "actor_codex.policy", "actor_codex.launch",
    "actor_broadcast.cli", "actor_broadcast.native", "actor_broadcast.scheduler", "actor_codex.commentary", "actor_codex.commentary_auth",
    "actor.core.v1.bridge_pb2_grpc", "actor.standard.communication.v1.communication_pb2",
    "extensions.agents_arena.v1.calibration_pb2", "extensions.agents_arena.v1.incidents_pb2",
    "actor_codex.brain", "actor_jev.classifier",
    "actor_autonomy.director", "actor_autonomy.jobs", "actor_autonomy.library",
    "actor_pettingzoo", "actor_research.cli", "actor_research.relay",
    "actor_vigil.launcher", "actor_vigil.handbook", "actor_vigil.social_brain",
    "actor_vigil.local_advisor", "extensions.vigil.v1.vigil_pb2",
]
for name in modules:
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(prefix), "Import escaped the installed wheel"
assert importlib.util.find_spec("openai_codex") is None
assert importlib.util.find_spec("typesafe_sdk") is None
assert importlib.util.find_spec("mlx_audio") is None
for package in ("torch", "transformers", "pettingzoo"):
    assert importlib.util.find_spec(package) is None
import actor_runtime
assert actor_runtime.__version__ == metadata.version("actor-runtime")
from actor_runtime.extensions import ExtensionRegistry
from actor_runtime.skills import SkillRegistry
from actor_runtime.brains import BrainRegistry
from actor_runtime.classifiers import EventRuleRegistry
extensions = ExtensionRegistry.discover()
assert set(extensions.packages) == {"actor.standard", "actor.standard.communication", "agents-arena", "vigil"}
skills = SkillRegistry.discover()
assert {"vigil.consult", "vigil.say", "vigil.share", "vigil.monitor", "vigil.craft", "vigil.travel",
        "vigil.navigate", "vigil.interact", "vigil.field_order", "vigil.market", "vigil.runes",
        "vigil.rescue"} <= set(skills.definitions)
assert {"actor.wait", "actor.send-message", "actor.wait-for-message",
        "agents-arena.start-calibration", "agents-arena.inspect-diagnostic",
        "agents-arena.submit-calibration", "agents-arena.wait-for-calibration",
        "agents-arena.select-role", "agents-arena.wait-for-incident", "agents-arena.inspect-cooling",
        "agents-arena.inspect-security-records", "agents-arena.repair-cooling", "agents-arena.maintenance-override",
        "agents-arena.share-investigation-evidence", "agents-arena.submit-investigation-report",
        "agents-arena.wait-for-incident-resolved", "agents-arena.cancel-investigation",
        "actor.remember-contradiction", "agents-arena.discuss", "agents-arena.await-discussion-update",
        "agents-arena.follow-visible-actor", "agents-arena.perform-task"} <= set(skills.definitions)
brains = BrainRegistry.discover()
assert {"vigil-pilot", "vigil-social", "vigil-company", "vigil-local"} <= set(brains.factories)
from actor_vigil.handbook import handbook
from actor_vigil import WATCH, pb
assert len(handbook().trades) == 6 and sum(len(t.orders) for t in handbook().trades) == 48
scripts = {ep.name: ep.value for ep in metadata.distribution("actor-runtime").entry_points
           if ep.group == "console_scripts"}
assert scripts["actor-research"] == "actor_research.cli:main"
assert {"scripted", "codex", "calibration-coordinator", "calibration-technician", "investigation-engineer",
        "investigation-sheriff", "maintenance-operator", "investigation-claimant"} <= set(brains.factories)
rules = EventRuleRegistry.discover()
from actor_runtime.extensions import type_url
assert rules.rules[(WATCH, "vigil", type_url(pb.WatchObservation))].data_policy == "session_only"
from actor_agents_arena import OWN_INVESTIGATION_VIEW, OwnInvestigationViewObservation
private_view_rule = rules.rules[(OWN_INVESTIGATION_VIEW, "agents-arena", type_url(OwnInvestigationViewObservation))]
assert private_view_rule.data_policy == "session_only"
assert private_view_rule.expiry_field == "expires_at_unix_ms"
from actor_runtime.launching import profiles
assert set(profiles()) == {"agents-arena", "vigil"}
import subprocess
doctor_process = subprocess.run([sys.executable, "-I", "-m", "actor_runtime.control", "doctor"],
    capture_output=True, text=True, timeout=15)
assert doctor_process.returncode == 0
doctor = json.loads(doctor_process.stdout)
assert doctor["authentication"] == "not_checked" and doctor["game_profiles"] == ["agents-arena", "vigil"]
assert doctor["selected_profile"]["name"] == "agents-arena"
assert doctor["optional_providers"] == {"codex_sdk": None, "jev_sdk": None}
for package, basename in [("actor.metadata", "standard.v1"),
    ("extensions.vigil.metadata", "vigil.v1"),
    ("actor.communication.metadata", "communication.v1"),
    ("extensions.agents_arena.metadata", "agents_arena.v1")]:
    data = resources.files(package)
    assert data.joinpath(basename + ".pb").read_bytes()
    assert data.joinpath(basename + ".json").read_bytes()
for name in ("operator.html", "operator.js", "operator.css", "overlay.html", "renderer.js", "audio-worklet.js"):
    assert resources.files("actor_broadcast.resources").joinpath(name).read_bytes()
from actor_codex.policy import restricted_catalog
assert restricted_catalog()["models"][0]["slug"] == "gpt-6-luna"
for name in ("CODEX-LICENSE.txt", "CODEX-NOTICE.txt"):
    assert resources.files("actor_codex").joinpath(name).read_bytes()
print(json.dumps({
    "runtime_version": metadata.version("actor-runtime"),
    "imports_from_installed_wheel": True,
    "optional_sdk_modules_absent": True,
    "generated_resources_present": True,
    "installed_actorctl_doctor_auth_free": True,
    "discovered_game_profiles": len(profiles()),
    "extension_versions": {name: package.version for name, package in extensions.packages.items()},
    "extension_schema_hashes": {name: package.schema_hash for name, package in extensions.packages.items()},
    "discovered_skills": len(skills.definitions), "discovered_brains": len(brains.factories),
    "discovered_event_rules": len(rules.rules),
    "installed_distribution_versions": {dist.metadata["Name"]: dist.version for dist in metadata.distributions()},
}, sort_keys=True))
'''


def copy_fixtures(staged, outside):
    """Copy explicit test inputs without a source tree or generated Python packages."""
    shutil.copytree(staged / "runtime/tests", outside / "runtime/tests",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
    inputs = [
        "generated/descriptors/actor-core.pb", "runtime/actor_vigil/rules.json",
        "examples/autonomy/garden.py", "examples/vigil/provision.json",
        "experiments/allocation/v1.json", "experiments/language/v1.json",
        "experiments/relay/v1.json", "experiments/vigil-social/strategy.json",
        "Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth/LetteringMetrics.json",
    ]
    inputs.extend("scripts/" + name + ".py" for name in (
        "launch-agent", "launch-scripted-agent", "verify-vigil", "vigil_room", "vigil_learning",
        "vigil_study", "vigil_compare"))
    datasets = ["experiments/vigil-language"] + ["docs/research/results/" + name for name in (
        "counsel-v1", "frontier-v1", "language-v1", "vigil-provision")]
    for folder in datasets:
        inputs.extend(path.relative_to(ROOT) for path in (ROOT / folder).iterdir()
                      if path.suffix in (".json", ".tsv") and path.is_file())
    for name in inputs:
        target = outside / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, target)


def check_crossing(directory, label):
    """Compare the game's track, the negotiated session and the supervisor's completion."""
    stage = "external turn game"
    try:
        def read(file):
            return json.loads((directory / file).read_text(encoding="utf-8"))
        launch, game, runtime = read("launch.json"), read("client.json"), read("runtime.json")
        session, = runtime["runtime"]["sessions"]
        match = runtime["match"]
        result = match["result"]
        drift = {"Bend-7b": -1, "Bend-7B": 1}[label]
        expected = [[0, 0], [1, 0], [2, drift], [2, 0], [3, 0], [4, 0]]
        if (launch["game"] != "rill" or launch["brain"] != "rill-pilot" or launch["state"] != "completed"
                or launch["cleanup_complete"] is not True or game["course"] != label
                or game["docked"] is not True or game["track"] != expected):
            raise VerificationError(stage, "course_or_cleanup_mismatch")
        if (session["game_id"] != "rill" or session["loaded_extensions"] != ["actor.standard"]
                or session["inboxes"] != {} or session["errors"] != [] or not session["session_id"]
                or session["commands_sent"] != 5 or session["observation_frames"] != 6
                or len(session["command_result_rtt_ms"]) != 5 or match["passed"] is not True
                or result["status"] != "completed" or result["authoritative_terminal"] is not True
                or result["reason"] != "docked" or result["outcome"].get("docked") is not True
                or result["measured_tokens"] != 0):
            raise VerificationError(stage, "incomplete_match")
        return session["session_id"]
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise VerificationError(stage, "invalid_evidence") from None


def verify_external_game(python, staged, outside, environment):
    # Run last to leave all existing wheel tests on the base installation.
    source = staged / "rill"
    shutil.copytree(ROOT / "examples/rill", source,
        ignore=shutil.ignore_patterns("__pycache__", "*.egg-info", "dist", "build"))
    target = staged / "game-wheel"
    target.mkdir()
    command("build external turn game", [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-index",
        "--no-build-isolation", "--disable-pip-version-check", "--wheel-dir", str(target), str(source)],
        cwd=outside, env=environment)
    wheel, = target.glob("actor_rill-*.whl")
    command("install external turn game", [str(python), "-I", "-m", "pip", "install", "--no-input",
        "--disable-pip-version-check", "--no-index", str(wheel)], cwd=outside, env=environment)
    suffix = ".exe" if os.name == "nt" else ""
    cli = python.with_name("actorctl" + suffix)
    player = python.with_name("rill-player" + suffix)
    sessions = set()
    for index, label in enumerate(("Bend-7b", "Bend-7B")):
        output = outside / f"crossing-{index}"
        command(f"join local course {label}", [str(cli), "join", label, "--game", "rill",
            "--client", str(player), "--headless", "--output", str(output)], cwd=outside, env=environment, timeout=45)
        sessions.add(check_crossing(output, label))
    if len(sessions) != 2:
        raise VerificationError("external turn game", "reused_session")
    return {"courses": 2, "commands": 10, "observation_frames": 12, "cleanup": True,
            "game_wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}


def stage_wheel(source, target):
    """Only the local copy is installed, and only after full source and RECORD verification."""
    if (source.is_symlink() or not source.is_file() or source.stat().st_size > 32 * 1024 * 1024
            or not source.name.startswith("actor_runtime-") or source.suffix != ".whl"):
        raise VerificationError("stage Runtime wheel", "invalid_file")
    shutil.copyfile(source, target / source.name)


def research_pins(specification):
    optional = specification["project"]["optional-dependencies"]
    return list(dict.fromkeys(pin for group in ("pettingzoo", "neural", "local-model") for pin in optional[group]))


RESEARCH_PROBE = r'''
import importlib
import importlib.metadata as metadata
import importlib.util
import json
from pathlib import Path
import sys

prefix = Path(sys.prefix).resolve()
versions = {}
for pin in sys.argv[1:]:
    package, expected = pin.split("==")
    versions[package] = metadata.version(package)
    assert versions[package] == expected
for name in ("actor_runtime", "actor_research", "actor_pettingzoo", "actor_minilm", "torch", "transformers",
             "pettingzoo.classic.rps_v2", "pettingzoo.classic.tictactoe_v3"):
    assert Path(importlib.import_module(name).__file__).resolve().is_relative_to(prefix)
for name in ("openai_codex", "typesafe_sdk", "mlx_audio"):
    assert importlib.util.find_spec(name) is None
print(json.dumps(versions, sort_keys=True))
'''


def install_research(python, staged, outside, environment, specification, ignored):
    source = staged / "classifiers/minilm"
    shutil.copytree(ROOT / "classifiers/minilm", source, ignore=ignored)
    classifier = tomllib.loads((source / "pyproject.toml").read_text())["project"]
    dist = staged / "build/minilm-dist"
    command("build MiniLM classifier from the checkout", [sys.executable, "-I", "-m", "pip", "wheel",
            "--no-index", "--no-deps", "--no-build-isolation", "--wheel-dir", str(dist), str(source)],
            cwd=outside, env=environment)
    wheels = list(dist.glob("actor_minilm_classifier-*.whl"))
    if len(wheels) != 1:
        raise VerificationError("inspect MiniLM classifier", "expected_one_wheel")
    pins = research_pins(specification)
    environment.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="2",
                       PYGAME_HIDE_SUPPORT_PROMPT="1", SDL_AUDIODRIVER="dummy")
    command("install research dependencies", [str(python), "-I", "-m", "pip", "install", "--no-input",
            "--disable-pip-version-check", "--only-binary=:all:", str(wheels[0]), *pins],
            cwd=outside, env=environment, timeout=900)
    command("check research dependencies", [str(python), "-I", "-m", "pip", "check"], cwd=outside, env=environment)
    output = command("isolated research import and version probe", [str(python), "-I", "-c", RESEARCH_PROBE, *pins,
                     classifier["name"] + "==" + classifier["version"]], cwd=outside, env=environment)
    return {"versions": json.loads(output.strip().splitlines()[-1]), "offline_models": True,
            "minilm_wheel_sha256": hashlib.sha256(wheels[0].read_bytes()).hexdigest()}


def failed_cases(document):
    """Identify a failure by order within its test, without retaining parameter values."""
    occurrences, failures = {}, []
    for case in document.iter("testcase"):
        module = case.get("classname", "").partition("[")[0]
        test = case.get("name", "").partition("[")[0]
        key = module, test
        occurrences[key] = occurrences.get(key, 0) + 1
        if case.find("failure") is not None or case.find("error") is not None:
            failures.append(dict(module=module, test=test, occurrence=occurrences[key]))
            if len(failures) == 20:
                break
    return failures


def verify(args, report):
    ignored = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", ".pytest_cache", "dist", "build")
    with tempfile.TemporaryDirectory(prefix="actor-runtime-wheel-check-") as temporary:
        workspace = Path(temporary)
        staged, outside = workspace / "source", workspace / "outside-checkout"
        staged.mkdir()
        outside.mkdir()
        shutil.copytree(ROOT / "runtime", staged / "runtime", ignore=ignored)
        shutil.copytree(ROOT / "generated/python", staged / "generated/python", ignore=ignored)
        specification = tomllib.loads((staged / "runtime/pyproject.toml").read_text())
        environment = {key: value for key, value in os.environ.items()
                       if key not in MODEL_ENV_KEYS | {"PYTHONPATH", "PYTHONHOME", "PYTEST_ADDOPTS", "VIRTUAL_ENV"}}
        environment["PYTHONNOUSERSITE"] = "1"
        wheelhouse = staged / "build/runtime-dist"
        wheelhouse.mkdir(parents=True)
        if args.wheel is None:
            command("build isolated wheel", [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
                "--disable-pip-version-check", "--no-input", "--wheel-dir", str(wheelhouse), str(staged / "runtime")],
                cwd=outside, env=environment)
        else:
            stage_wheel(args.wheel, wheelhouse)
        wheels = list(wheelhouse.glob("actor_runtime-*.whl"))
        if len(wheels) != 1:
            raise VerificationError("inspect wheel", "expected_one_wheel")
        wheel = wheels[0]
        # Apply the same file-by-file payload, entry point and RECORD checks
        # used for release packaging, including new optional dependencies.
        try:
            checked = runpy.run_path(str(ROOT / "scripts/package-release.py"))["runtime_wheel"](staged)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            raise VerificationError("compare wheel with source", type(exc).__name__) from exc
        if checked != wheel:
            raise VerificationError("compare wheel with source", "unexpected_path")
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            required = {
                "actor_autonomy/director.py", "actor_autonomy/jobs.py", "actor_research/cli.py",
                "actor_pettingzoo/__init__.py", "actor_vigil/rules.json", "actor_vigil/social.py",
                "actor_vigil/local_worker.py", "actor_vigil/neighbours.py",
                "actor_vigil/discussion.py", "actor_vigil/retreat.py", "actor_vigil/street.py",
                "extensions/vigil/v1/vigil_pb2.py",
                "extensions/vigil/metadata/vigil.v1.pb", "extensions/vigil/metadata/vigil.v1.json",
                "actor/communication/metadata/communication.v1.json",
                "actor/communication/metadata/communication.v1.pb",
                "actor/standard/communication/v1/communication_pb2.py",
                "extensions/agents_arena/v1/calibration_pb2.py",
                "extensions/agents_arena/v1/incidents_pb2.py",
                "extensions/agents_arena/metadata/agents_arena.v1.pb",
                "actor_standard_communication/skills.py", "actor_runtime/privacy.py", "actor_runtime/inbox.py",
                "actor_agents_arena/investigation.py", "actor_agents_arena/investigation_brain.py",
                "actor_agents_arena/investigation_events.py",
                "actor_runtime/control.py", "actor_runtime/launching.py", "actor_runtime/knowledge_skills.py",
                "actor_agents_arena/social_discussion.py", "actor_agents_arena/social_pursuit.py",
                "actor_agents_arena/launcher.py", "actor_agents_arena/social_layout.json", "actor_codex/catalog.py",
                "actor_broadcast/native.py", "actor_broadcast/cli.py", "actor_codex/commentary.py",
                "actor_codex/policy.py", "actor_codex/launch.py", "actor_codex/gpt6_luna_policy_model.json",
                "actor_codex/commentary_auth.py",
                "actor_codex/CODEX-LICENSE.txt", "actor_codex/CODEX-NOTICE.txt",
                "extensions/agents_arena/v1/broadcast_pb2.py",
                "actor_broadcast/resources/operator.html", "actor_broadcast/resources/overlay.html",
                "actor_broadcast/resources/audio-worklet.js",
            }
            if not required <= names or any(".egg-info/" in name for name in names):
                raise VerificationError("inspect wheel", "missing_or_invalid_package_files")
        report["wheel"] = {"version": specification["project"]["version"], "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
                           "bytes": wheel.stat().st_size, "required_generated_files_present": True,
                           "release_payload_verified": True}
        venv = workspace / "venv"
        command("create fresh environment", [sys.executable, "-m", "venv", str(venv)], cwd=outside, env=environment)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        environment["PATH"] = str(python.parent) + os.pathsep + environment.get("PATH", "")
        dev = specification["project"]["optional-dependencies"]["dev"]
        broadcast = specification["project"]["optional-dependencies"]["broadcast"]
        command("install wheel and base/dev/broadcast dependencies", [str(python), "-I", "-m", "pip", "install", "--no-input",
            "--disable-pip-version-check", "--only-binary=:all:", str(wheel), *dev, *broadcast], cwd=outside, env=environment)
        output = command("isolated import/resources/plugin probe", [str(python), "-I", "-c", PROBE], cwd=outside, env=environment)
        report["isolated_probe"] = json.loads(output.strip())
        if report["isolated_probe"]["runtime_version"] != specification["project"]["version"]:
            raise VerificationError("installed wheel identity", "runtime_version_mismatch")
        if args.research:
            report["research"] = install_research(python, staged, outside, environment, specification, ignored)
        # Copy fixtures only. No runtime source package, generated Python tree,
        # editable installation or checkout path is available to test imports.
        copy_fixtures(staged, outside)
        result = outside / "pytest-results.xml"
        started = time.monotonic()
        failure = None
        try:
            command("complete Runtime tests against installed wheel", [str(python), "-I", "-m", "pytest", "runtime/tests", "-q",
                "-o", "asyncio_mode=auto", "--rootdir", str(outside), "--junitxml", str(result)],
                cwd=outside, env=environment, timeout=args.test_timeout)
        except VerificationError as error:
            failure = error
        if result.exists():
            document = ET.parse(result).getroot()
            suites = document
            suites = [suites] if suites.tag == "testsuite" else suites.findall("testsuite")
            totals = {name: sum(int(suite.get(name, 0)) for suite in suites)
                      for name in ("tests", "failures", "errors", "skipped")}
            totals["passed"] = totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
            report["tests"] = {**totals, "duration_seconds": time.monotonic() - started,
                "source": "copied fixtures, installed wheel imports only", "model_authentication_used": False}
            # Names aid local diagnosis without recording assertions, fixture
            # values, captured output, or parameter IDs that might contain data.
            if failures := failed_cases(document):
                report["tests"]["failed_cases"] = failures
        if failure:
            raise failure
        if not report.get("tests", {}).get("passed"):
            raise VerificationError("test evidence", "missing_test_result")
        if args.research and os.name == "posix" and report["tests"]["skipped"]:
            raise VerificationError("research tests", "unexpected_skipped_tests")
        report["external_game"] = verify_external_game(python, staged, outside, environment)
        if args.export_wheel_dir is not None:
            retained = export_wheel(wheel, args.export_wheel_dir, report["wheel"]["sha256"])
            report["wheel"]["retained_artifact"] = {
                "file": retained.name, "sha256": report["wheel"]["sha256"], "exact_verified_bytes": True,
                "path": retained.relative_to(ROOT).as_posix() if retained.is_relative_to(ROOT) else "[external output directory]"}
        report["passed"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/milestone5-package.json")
    parser.add_argument("--test-timeout", type=float, default=480)
    parser.add_argument("--wheel", type=Path, help="Verify an existing Runtime wheel against the matching checkout")
    parser.add_argument("--research", action="store_true", help="Include MiniLM, PettingZoo and local neural tests")
    parser.add_argument("--export-wheel-dir", type=Path, help="Retain the exact wheel only after verification passes; refuses different existing bytes")
    args = parser.parse_args()
    if args.wheel is not None and (args.output.resolve() == args.wheel.resolve()
            or args.output.exists() and args.wheel.exists() and args.output.samefile(args.wheel)):
        parser.error("the report cannot replace the input wheel")
    if not 30 <= args.test_timeout <= 1800:
        parser.error("--test-timeout must be between 30 and 1800 seconds")
    report = {"scope": "Isolated real-wheel packaging and deterministic Runtime tests; no live multiplayer/model claim",
        "created_at": datetime.now(timezone.utc).isoformat(), "passed": False,
        "provider_sdk_extras_installed": False, "model_authentication_used": False}
    started = time.monotonic()
    try:
        verify(args, report)
    except VerificationError as error:
        report["failure"] = {"stage": error.stage, "kind": error.kind, "returncode": error.returncode}
    except Exception as error:
        report["failure"] = {"stage": "verification", "kind": type(error).__name__}
    report["duration_seconds"] = time.monotonic() - started
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"passed": report["passed"], "tests": report.get("tests"),
                      "failure": report.get("failure"), "report": str(args.output.resolve())}, indent=2))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
