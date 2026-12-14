"""Recreate selected evidence offline, using only the checked-in inputs."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys

from actor_research import artifacts


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "docs/research/results"
DATA = ROOT / "experiments"
CLI = ("-m", "actor_research.cli")


@dataclass(frozen=True)
class Case:
    name: str
    group: str
    command: tuple
    include: tuple[str, ...] = ()


def studies():
    """Only fixed programs from this checkout may run. No command comes from an archive."""
    for name, task, group, check in [
        ("relay-skills", "induce", "core", ("reuse.jsonl",)),
        ("relay-v1", "relay", "core", ("weights.json", "matches.jsonl")),
        ("allocation-v1", "assignment", "core", ("blocks.json",)),
        ("testimony-v1", "testimony", "core", ("scenes.jsonl",)),
        ("testimony-shift", "testimony", "core", ("scenes.jsonl",)),
        ("relay-robust", "robust", "neural", ("matches.jsonl", "nets-30000.json",
                                              "nets-33000.json", "nets-36000.json")),
        ("duel-v1", "duel", "pettingzoo", ("training.jsonl", "matches.jsonl")),
        ("frontier-v1", "frontier", "pettingzoo", ("training.jsonl", "matches.jsonl", "moves.json")),
        ("simultaneous-v1", "simultaneous", "pettingzoo", ()),
    ]:
        suite, protocol = name.split("-")
        yield Case(name, group, (*CLI, task, "--config", DATA / suite / f"{protocol}.json"), check)
    for protocol in ("v1", "order", "holdout"):
        name = f"language-{protocol}"
        yield Case(name, "language", (*CLI, "language", "--config", DATA / "language" / f"{protocol}.json",
                                       "--replay", RESULTS / name), ("matches.jsonl",))
    yield Case("counsel-v1", "language", (*CLI, "counsel", "--config", DATA / "vigil-social/strategy.json",
                                         "--replay", RESULTS / "counsel-v1"), ("policies.json",))
    yield Case("vigil-families", "language", (*CLI, "counsel", "--config", DATA / "vigil-social/families.json",
                                              "--replay", RESULTS / "vigil-families"), ("policies.json",))
    corpus = DATA / "vigil-language"
    yield Case("vigil-intents", "language", (*CLI, "intents", "--data", corpus, "--replay",
                                            RESULTS / "vigil-intents"), ("votes.json",))
    yield Case("vigil-turns", "language", (ROOT / "scripts/vigil_group_turns.py", "--study", "--repeats", "1"))
    if (RESULTS / "vigil-greetings").is_dir():
        yield Case("vigil-greetings", "language", (ROOT / "scripts/vigil_greeting_check.py",))
    yield Case("vigil-turns-timing", "language", (ROOT / "scripts/vigil_group_turns.py", "--study",
                                                 "--client-timing", "--repeats", "1"))
    for name in ("vigil-travellers", "vigil-travellers-cpu"):
        yield Case(name, "language", (ROOT / "scripts/vigil_reading.py", "--data", corpus,
                                      "--replay", RESULTS / name), ("votes.json",))
    yield Case("vigil-reword-score", "language", (ROOT / "scripts/vigil_reword.py", "score",
               "--source", RESULTS / "vigil-reword", "--labels", corpus / "review.json"))
    yield Case("vigil-queue", "language", (ROOT / "scripts/vigil_queue.py", "--replay",
                                          RESULTS / "vigil-queue"), ("rows.json",))
    for name in ("vigil-prefix-cpu", "vigil-prefix-mps", "vigil-prefix-smol-evidence",
                 "vigil-prefix-smol-brief", "vigil-prefix-qwen-brief"):
        yield Case(name, "language", (ROOT / "scripts/vigil_prefix.py", "--replay",
                                      RESULTS / name), ("rows.json",))
    for name in ("vigil-projection-cpu", "vigil-projection-mps"):
        yield Case(name, "language", (ROOT / "scripts/vigil_projection.py", "--replay",
                                      RESULTS / name), ("rows.json",))
    yield Case("vigil-letter-calibration", "language", (ROOT / "scripts/vigil_calibration.py", "--replay",
               RESULTS / "vigil-letter-calibration"), ("rows.json",))
    yield Case("vigil-continuations", "language", (ROOT / "scripts/vigil_continuations.py", "--replay",
               RESULTS / "vigil-continuations"), ("rows.json",))
    yield Case("vigil-balanced", "language", (ROOT / "scripts/vigil_balanced.py", "--replay",
               RESULTS / "vigil-balanced"), ("rows.json",))
    yield Case("vigil-knowledge", "language", (ROOT / "scripts/vigil_knowledge.py", "--replay",
               RESULTS / "vigil-knowledge"), ("rows.json",))
    yield Case("vigil-margin", "language", (ROOT / "scripts/vigil_margin.py", "--replay",
                                           RESULTS / "vigil-margin"), ("rows.json",))
    yield Case("vigil-transitions", "language", (ROOT / "scripts/vigil_retrain.py", "--replay",
                                                RESULTS / "vigil-transitions"), ("edges.json", "values.json"))
    for cohort in ("fit", "agents", "coordination", "timing"):
        name = f"vigil-claims-{cohort}"
        if cohort == "fit" or (RESULTS / name).is_dir():
            files = ("patterns.json", "weights.json") if cohort == "fit" else ("blocks.json",)
            yield Case(name, "witnesses", (ROOT / "scripts/vigil_claims.py", "replay", "--path",
                                           RESULTS / name), files)
        extra = f"vigil-corroboration-{cohort}"
        if cohort != "fit" and (RESULTS / extra).is_dir():
            yield Case(extra, "witnesses", (ROOT / "scripts/vigil_corroboration.py", "--replay",
                                           RESULTS / extra), ("patterns.json",))
    for cohort in ("channels", "agents"):
        name = f"vigil-expression-{cohort}"
        if (RESULTS / name).is_dir():
            yield Case(name, "language", (ROOT / "scripts/vigil_expression.py", "replay",
                                           "--path", RESULTS / name), ("patterns.json",))
    for name in ("vigil-deliberation", "vigil-deliberation-repeat"):
        yield Case(name, "core", (ROOT / "scripts/vigil_deliberation.py", "--replay",
                                   RESULTS / name), ("rows.json", "measurement.json"))
    yield Case("vigil-options", "core", (ROOT / "scripts/vigil_options.py", "--rules-version", "2", "--receipt",
               RESULTS / "vigil-options/offers.json"), ("offers.json",))
    yield Case("vigil-repairs", "core", (ROOT / "scripts/vigil_repairs.py", "--receipt",
               RESULTS / "vigil-repairs/advice.json"), ("advice.json",))
    for panel, name in (("inquiry", "vigil-findings"), ("professions", "vigil-findings-professions")):
        if (RESULTS / name).is_dir():
            yield Case(name, "witnesses", (ROOT / "scripts/vigil_findings.py", "--panel", panel,
                       "--scores", RESULTS / ("vigil-" + panel), "--logs", RESULTS / ("vigil-" + panel + "-logs"),
                       "--replay", RESULTS / name), ("blocks.json",))
    for panel in ("channels", "coordination", "timing"):
        name = "vigil-horizons-" + panel
        if (RESULTS / name).is_dir():
            yield Case(name, "witnesses", (ROOT / "scripts/vigil_horizons.py", "--panel", panel,
                       "--replay", RESULTS / name), ("blocks.json",))
    for panel in ("channels", "coordination", "agents", "professions", "timing", "transfer"):
        name = "vigil-intentions-" + panel
        if (RESULTS / name).is_dir():
            yield Case(name, "witnesses", (ROOT / "scripts/vigil_horizons.py", "--panel", panel,
                       "--declared", "--replay", RESULTS / name), ("blocks.json",))
    for panel in ("agents", "transfer"):
        name = "vigil-overlap-" + panel
        if (RESULTS / name).is_dir():
            yield Case(name, "witnesses", (ROOT / "scripts/vigil_horizons.py", "--panel", panel,
                       "--overlap", "--replay", RESULTS / name), ("blocks.json",))
    for portion in ("initial", "followup"):
        name = "vigil-recipients-" + portion
        if (RESULTS / name).is_dir():
            yield Case(name, "witnesses", (ROOT / "scripts/vigil_recipients.py", "--group", portion,
                       "--replay", RESULTS / name), ("blocks.json",))
    for method in ("partners", "retreat"):
        name = "vigil-" + method
        if (RESULTS / name).is_dir():
            yield Case(name, "witnesses", (ROOT / f"scripts/vigil_{method}.py",
                       "--replay", RESULTS / name), ("blocks.json",))
    import vigil_results
    for method in ("cutoff", "later"):
        for panel in vigil_results.EXTRA:
            name = f"vigil-{method}-" + panel
            if (RESULTS / name).is_dir():
                yield Case(name, "witnesses", (ROOT / f"scripts/vigil_{method}.py", "--panel", panel,
                           "--scores", RESULTS / vigil_results.archive_name(panel),
                           "--logs", RESULTS / vigil_results.log_name(panel),
                           "--replay", RESULTS / name), ("blocks.json",))
    for method, groups in (("waiting", ("coordination", "routes", "inquiry", "professions")),
                           ("substitutions", ("verdict", "verdict-minute")),
                           ("pauses", ("verdict-minute",)),
                           ("spillover", ("morning", "steward")),
                           ("whispers", ("visits",)),
                           ("availability", ("sharing",)),
                           ("coverage", ("care", "response"))):
        for panel in groups:
            name = f"vigil-{method}-{panel}"
            if (RESULTS / name).is_dir():
                yield Case(name, "witnesses", (ROOT / f"scripts/vigil_{method}.py", "--panel", panel,
                           "--scores", RESULTS / ("vigil-" + panel), "--logs", RESULTS / ("vigil-" + panel + "-logs"),
                           "--replay", RESULTS / name), ("blocks.json",))
    for ext in ("-before", "", "-1702", "-1703", "-1704"):
        name = "vigil-transit" + ext
        yield Case(name, "transit", (ROOT / "scripts/vigil_transit.py", "--config", DATA / "transit/v1.json",
                                     "--rules-version", "1", "--matrix", RESULTS / name / "matrix.json"),
                   ("matrix.json",))
    for name in ("vigil-footprint-morning", "vigil-footprint-council"):
        if (RESULTS / name).is_dir():
            yield Case(name, "render", (ROOT / "scripts/vigil_footprint.py", "--replay",
                                       RESULTS / name), ("blocks.json",))
    for name in ("vigil-frames-before", "vigil-frames"):
        if (RESULTS / name).is_dir():
            yield Case(name, "render", (ROOT / "scripts/vigil_frames.py", "replay", "--path",
                                       RESULTS / name), ("frames.json",))


def execute(output, selected):
    output = output.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    failed, passed = [], 0
    env = dict(os.environ, HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="1",
               PYGAME_HIDE_SUPPORT_PROMPT="1", PYTHONUTF8="1")
    for case in selected:
        result = output / case.name
        reference = RESULTS / case.name
        try:
            artifacts.verify(reference)
            print(f"Starting {case.name}", flush=True)
            subprocess.run([sys.executable, *case.command, "--output", result], check=True,
                           env=env, timeout=1800)
            if case.name == "vigil-claims-fit":
                from vigil_claims import match_fit
                checked = match_fit(reference, result)
            else:
                checked = artifacts.match(reference, result, include=case.include)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failed.append(case.name)
            print(f"Failed {case.name}. {error}", file=sys.stderr, flush=True)
        else:
            passed += 1
            print(f"Matched {case.name}, {checked} files by SHA-256", flush=True)
    print(f"Matched {passed} studies. Failures {len(failed)}.")
    if failed:
        raise SystemExit("Unmatched runs " + ", ".join(failed))


def main(argv=None):
    cases = tuple(studies())
    groups = sorted({c.group for c in cases})
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new directory for regenerated runs")
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--group", action="append", choices=groups + ["all"],
                        help="repeat for multiple groups, defaults to core and language")
    select.add_argument("--only", action="append", choices=[c.name for c in cases])
    args = parser.parse_args(argv)
    chosen = args.group or ["core", "language"]
    if args.only:
        selected = [case for case in cases if case.name in args.only]
    else:
        selected = [case for case in cases if case.group in chosen or "all" in chosen]
    execute(args.output, selected)


if __name__ == "__main__":
    main()
