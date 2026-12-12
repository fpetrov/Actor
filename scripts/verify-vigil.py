#!/usr/bin/env python3
"""Run Vigil Play Mode scenarios on a disposable copy of the source checkout."""
import argparse
import json
import os
from pathlib import Path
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
    return project


def run(editor: Path, project: Path, results: Path, suite: str, timeout: int) -> dict:
    log = results / f"{suite}.log"
    receipt = results / suite
    verification = "Guild" if suite in GUILD else suite.title()
    command = [str(editor), "-batchmode", "-projectPath", str(project), "-buildTarget", "StandaloneOSX",
               "-standaloneBuildSubtarget", "Player", "-executeMethod",
               f"Actor.Presentation.FordFlat.Editor.Ford{verification}Verification.Run",
               f"-ford{suite.title()}Proof", str(receipt), "-logFile", str(log)]
    started = time.monotonic()
    try:
        result = subprocess.run(command, timeout=timeout, check=False)
        status = result.returncode
    except subprocess.TimeoutExpired:
        status = "timeout"
    lines = log.read_text(errors="replace").splitlines() if log.is_file() else []
    checks = [line for line in lines if line.startswith(f"FORD_{verification.upper()}_CHECK ")]
    passed = status == 0 and bool(checks)
    if suite in GUILD:
        report = receipt / "checks.txt"
        passed = passed and report.is_file() and len(report.read_text().splitlines()) == len(checks)
    return {"suite": suite, "passed": passed, "exit": status, "checks": len(checks),
            "seconds": round(time.monotonic() - started, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unity", type=Path, default=Path(os.environ.get("ACTOR_UNITY", EDITOR)))
    parser.add_argument("--suites", nargs="+", choices=SUITES, default=SUITES)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per suite, including project import")
    parser.add_argument("--output", type=Path, help="new results directory, default under build/")
    parser.add_argument("--refresh-rules", action="store_true",
                        help="replace the packaged public handbook after the jobs suite passes")
    args = parser.parse_args()
    if args.refresh_rules and "jobs" not in args.suites:
        parser.error("--refresh-rules requires the jobs suite")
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
            record = run(args.unity.resolve(), project, results, suite, args.timeout)
            if suite == "jobs" and record["passed"]:
                record["handbook_matches"] = check_handbook(results / suite, refresh=args.refresh_rules)
                record["passed"] = record["handbook_matches"]
            print(json.dumps(record), flush=True)
            reports.append(record)
            (results / "summary.json").write_text(json.dumps(reports, indent=2) + "\n")
    return 0 if all(record["passed"] for record in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
