#!/usr/bin/env python3
"""Run Vigil Play Mode scenarios on a disposable copy of the source checkout."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
EDITOR = Path("/Applications/Unity/Hub/Editor/6000.6.4f1/Unity.app/Contents/MacOS/Unity")
GUILD = ("guild", "online", "jobs", "market", "council")
SUITES = (*GUILD, "monster", "patrol", "touch")
HANDBOOK = ROOT / "runtime" / "actor_vigil" / "rules.json"


def check_handbook(receipt: Path, *, refresh: bool = False) -> bool:
    """Keep game knowledge in the Python wheel tied to the actual Unity catalog."""
    try:
        # JsonUtility widens single-precision timers. Keep microseconds without
        # serializing artifacts such as 1.7999999523162842 in model prompts.
        rules = json.loads((receipt / "rules.json").read_text(encoding="utf-8-sig"),
                           parse_float=lambda value: round(float(value), 6))
        if refresh:
            HANDBOOK.parent.mkdir(exist_ok=True)
            HANDBOOK.write_text(json.dumps(rules, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return rules == json.loads(HANDBOOK.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Could not verify Vigil rules ({error})", flush=True)
        return False


def prepare(directory: Path) -> Path:
    project = directory / "Agents Arena"
    for path in ["Agents Arena/Assets", "Agents Arena/Packages", "Agents Arena/ProjectSettings",
                 "packages", "shared", "generated"]:
        shutil.copytree(ROOT / path, directory / path,
                        ignore=shutil.ignore_patterns("obj", "bin", "__pycache__", ".DS_Store"))
    # In batch mode 6000.6 may index an empty list on a fresh project.
    # Seed only the default index for this disposable project. Never copy
    # the developer's UserSettings or use their open project for tests.
    settings = project / "UserSettings"
    settings.mkdir()
    (settings / "Search.index").write_text(json.dumps({
        "name": "Assets", "roots": ["Assets", "Packages"], "includes": [],
        "excludes": ["Assets/Temp/", "Assets/External/"],
        "options": {"types": True, "properties": True, "extended": False, "dependencies": True},
        "baseScore": 999}), encoding="utf-8")
    return project


def diagnostics(lines):
    """Detect exceptions even if the Play Mode driver recorded all assertions."""
    failures, metrics = [], []
    for number, line in enumerate(lines, start=1):
        if re.match(r"^(?:Unhandled [Ee]xception|[\w.+]+Exception|Assertion failed|Fatal error)\b", line):
            failures.append(number)
        if not line.startswith(("VIGIL_ALLOC ", "VIGIL_WIRE ", "VIGIL_PRIMITIVE ", "VIGIL_LABELS ",
                                "VIGIL_SOUND ", "VIGIL_TRAVEL ", "VIGIL_TRANSIT ")):
            continue
        words = line.split()
        row = {"test": words[0]}
        for token in words[1:]:
            key, _, value = token.partition("=")
            if not value:
                if key in ("Whisper", "Talk", "Call"):
                    row["mode"] = key
            elif re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]*", key):
                if re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                    row[key] = float(value) if "." in value else int(value)
                elif key == "step" and value in ("server8", "stock8", "client1", "watch1"):
                    row[key] = value
        metrics.append(row)
    return failures, metrics


def run(editor: Path, project: Path, results: Path, suite: str, timeout: int, *,
        transit=False, transit_seed=1701) -> dict:
    log = results / f"{suite}.log"
    receipt = results / suite
    verification = "Guild" if suite in GUILD else suite.title()
    command = [str(editor), "-batchmode", "-disableaudio", "-projectPath", str(project), "-buildTarget", "StandaloneOSX",
               "-standaloneBuildSubtarget", "Player", "-executeMethod",
               f"Actor.Presentation.FordFlat.Editor.Ford{verification}Verification.Run",
               f"-ford{suite.title()}Proof", str(receipt), "-logFile", str(log)]
    if suite == "jobs" and transit:
        command.extend(["-vigilTransit", "-vigilTransitSeed", str(transit_seed)])
    started = time.monotonic()
    try:
        result = subprocess.run(command, timeout=timeout, check=False)
        status = result.returncode
    except subprocess.TimeoutExpired:
        status = "timeout"
    lines = log.read_text(errors="replace").splitlines() if log.is_file() else []
    checks = [line for line in lines if line.startswith(f"FORD_{verification.upper()}_CHECK ")]
    failures, metrics = diagnostics(lines)
    passed = status == 0 and bool(checks) and not failures
    if suite in GUILD:
        report = receipt / "checks.txt"
        passed = passed and report.is_file() and len(report.read_text().splitlines()) == len(checks)
    if suite == "jobs" and transit:
        passed = passed and (receipt / "transit.json").is_file() and any(
            m["test"] == "VIGIL_TRANSIT" and m.get("seed") == transit_seed
            and m.get("stalled") == m.get("unresolved") == 0 and m.get("points", 0) >= 2
            and m.get("legs") == m["points"] ** 2 for m in metrics)
    if metrics:
        (results / f"{suite}-metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    return {"suite": suite, "passed": passed, "exit": status, "checks": len(checks),
            "exception_lines": failures,
            "seconds": round(time.monotonic() - started, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unity", type=Path, default=Path(os.environ.get("ACTOR_UNITY", EDITOR)))
    parser.add_argument("--suites", nargs="+", choices=SUITES, default=SUITES)
    parser.add_argument("--transit", action="store_true", help="measure travel between all public stops in jobs")
    parser.add_argument("--transit-seed", type=int, default=1701, help="seed for the route fixture's altars")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per suite, including project import")
    parser.add_argument("--output", type=Path, help="new results directory, default under build/")
    parser.add_argument("--refresh-rules", action="store_true",
                        help="replace the packaged public handbook after the jobs suite passes")
    args = parser.parse_args()
    if args.refresh_rules and "jobs" not in args.suites:
        parser.error("--refresh-rules requires the jobs suite")
    if args.transit and "jobs" not in args.suites:
        parser.error("--transit requires the jobs suite")
    if not 0 <= args.transit_seed < 2**31:
        parser.error("--transit-seed must be a nonnegative Int32")
    if not args.unity.is_file() or args.timeout <= 0:
        parser.error("Supply a Unity executable and a positive timeout")
    (ROOT / "build").mkdir(exist_ok=True)
    if args.output:
        results = args.output.resolve()
        results.mkdir(parents=True, exist_ok=False)
    else:
        results = Path(tempfile.mkdtemp(prefix="vigil-checks-", dir=ROOT / "build"))
    print(results, flush=True)
    reports = []
    with tempfile.TemporaryDirectory(prefix="vigil-playmode-", dir=ROOT / "build") as folder:
        project = prepare(Path(folder))
        for suite in dict.fromkeys(args.suites):
            record = run(args.unity.resolve(), project, results, suite, args.timeout,
                         transit=args.transit, transit_seed=args.transit_seed)
            if suite == "jobs" and record["passed"]:
                record["handbook_matches"] = check_handbook(results / suite, refresh=args.refresh_rules)
                record["passed"] = record["handbook_matches"]
            print(json.dumps(record), flush=True)
            reports.append(record)
            (results / "summary.json").write_text(json.dumps(reports, indent=2) + "\n")
    return 0 if all(record["passed"] for record in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
