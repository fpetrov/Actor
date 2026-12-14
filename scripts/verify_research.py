"""Verify the research inventory and paired results offline, without credentials or private logs."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import re

from actor_research import artifacts
import research_sources
import vigil_budget
import vigil_home_results
import vigil_retrain
import vigil_results

BASE = Path(__file__).resolve().parents[1]
DOCS = BASE / "docs/research"
STATUSES = {"audit", "benchmark", "companion", "development", "field", "panel", "pilot",
            "profile", "withdrawn"}
SIDECARS = {"beliefs": "vigil.perspectives.v1", "openings": "vigil.openings.v1"}


def exact(folder, expected):
    actual = {item.name for item in folder.iterdir() if item.name != ".DS_Store"}
    if folder.is_symlink() or actual != set(expected):
        raise ValueError(f"Unexpected or missing files under {folder.name} {sorted(actual ^ set(expected))}")


def check_practice(config, report, manifest):
    """Check the binding to the installed home policy, independently of the earlier cohorts."""
    from vigil_practice import SOURCES

    cases = config["cases"]
    helpers = config["helpers"]
    settings = dict(seats=4, channels="personal", timeout_seconds=420)
    if (set(config) != {"study", "runtime", "build", "source", "runner", "helpers", "profiles",
                        "controls", "cases", *settings}
            or config["study"] != "vigil.practice.v1"
            or not isinstance(config["runtime"], str)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:\+vigil\.[0-9]+)?", config["runtime"])
            or set(report) != {"config_sha256", "checks", "logs_sha256", "totals"}
            or report["config_sha256"] != artifacts.digest(config)
            or artifacts.digest(settings) != artifacts.digest({k: config[k] for k in settings})
            or helpers.keys() != {m.__name__ for m in SOURCES}
            or manifest["source_sha256"] != {"__main__": config["runner"], **helpers}
            or type(config["profiles"]) is not list or type(config.get("controls")) is not list
            or len(config["profiles"]) != 3 or len(config["controls"]) != 3
            or set(config["build"]) != {"assembly", "executable"}):
        raise ValueError("Mismatch between the home game checks, runner and installed policy")
    vigil_home_results.verify(report["checks"], cases)
    totals = dict(rooms=len(cases), guests=4 * len(cases), affected_rooms=0, guest_errors=0, authority_errors=0)
    if artifacts.digest(report["totals"]) != artifacts.digest(totals):
        raise ValueError("Incomplete or erroneous home game checks")
    profiles = config["profiles"] + config["controls"]
    for sha in (report["logs_sha256"], config["source"], *profiles, *config["build"].values(),
                *manifest["source_sha256"].values()):
        vigil_results.digest(sha)
    if len(set(profiles)) != 6:
        raise ValueError("Control and follow-up profiles must be distinct")


def check_greetings(entries, manifests, configs, reports):
    """Require identical fixtures and an isolated change to local turn selection."""
    versions = ("vigil-greetings-before", "vigil-greetings-narrow", "vigil-greetings")
    names = {n for n, c in configs.items() if n in versions or c.get("study") == "vigil.greetings.v1"}
    if not names:
        return
    if names != set(versions):
        raise ValueError("Missing greeting comparison")
    import vigil_greeting_check as check
    expected = artifacts.digest(check.plan("hello"))
    for name in versions:
        cfg, report = configs[name], reports[name]
        if (entries[name]["status"] != "benchmark" or artifacts.digest(cfg) != expected
                or set(manifests[name]["files_sha256"]) != {"config.json", "report.json"}
                or set(report) != {"config_sha256", "totals", "answers"} or report["config_sha256"] != expected
                or artifacts.digest(report["totals"]) != artifacts.digest(check.totals(cfg, report["answers"]))):
            raise ValueError("Inconsistent greeting schedules or totals")
    ordered = [manifests[n]["source_sha256"] for n in versions]
    sources = {"__main__", "actor_research.artifacts", "actor_vigil.dialogue", "actor_vigil.initiative",
               "actor_vigil.jobs", "actor_vigil.neighbours", "actor_vigil.social", "actor_vigil.social_memory",
               "actor_vigil.strategy", "vigil_group_turns"}
    if (any(set(source) != sources for source in ordered)
            or any(len({source[k] for source in ordered}) != (3 if k == "actor_vigil.neighbours" else 1)
                   for k in sources)):
        raise ValueError("Expected the same setup with only local response timing changed")


def inventory(root, registry):
    if registry.get("format") != "actor.evidence.v1":
        raise ValueError("Unknown research inventory")
    entries = registry["archives"]
    diagnostics = registry["diagnostics"]
    if entries.keys() & diagnostics.keys() or not entries:
        raise ValueError("Each study belongs to one evidence category")
    exact(root, entries.keys() | diagnostics.keys())
    legacy = 0
    for name, checks in diagnostics.items():
        folder = root / name
        exact(folder, checks)
        for filename, expected in checks.items():
            item = folder / filename
            if (not filename.endswith(".json") or filename == "manifest.json" or item.is_symlink()
                    or not item.is_file() or artifacts.checksum(item) != expected):
                raise ValueError(f"Changed diagnostic file in {name}")
            legacy += 1
    manifests, configs, reports = {}, {}, {}
    for name, meta in entries.items():
        if (meta.get("status") not in STATUSES or not re.fullmatch(r"[0-9a-f]{40}", meta["code"])
                or "unresolved" in meta and meta["status"] != "development"):
            raise ValueError(f"Invalid source or status for {name}")
        if "entry_code" in meta:
            if (meta["status"] != "pilot" or not isinstance(meta["entry_code"], str)
                    or not re.fullmatch(r"[0-9a-f]{40}", meta["entry_code"])):
                raise ValueError(f"Invalid measurement revision for {name}")
            research_sources.module_path("__main__", meta)
        folder = root / name
        if folder.is_symlink():
            raise ValueError("Linked archives are outside this inventory")
        manifest = artifacts.verify(folder)
        exact(folder, {"manifest.json", *manifest["files_sha256"]})
        for f in manifest["files_sha256"]:
            if not f.endswith(".json") or f.startswith(("private-", "match-")):
                raise ValueError(f"Unexpected public file in {name}")
        config = artifacts.read_json(folder / "config.json")
        report = artifacts.read_json(folder / "report.json", 8_000_000)
        if (config.get("study") not in ("vigil.history.v1", "vigil.logs.v1")
                and report.get("config_sha256") != manifest["config_sha256"]):
            raise ValueError(f"Results are not linked to the input for {name}")
        if config.get("study") == "simultaneous.v1":
            from actor_research.simultaneous import verify
            verify(folder)
        if config.get("study") == "vigil.morning.v1":
            from vigil_morning import verify
            verify(folder)
        if config.get("study") == "vigil.council.monitor.v1":
            from vigil_deliberation import checked
            _, capture = checked(folder)
            if capture is None or not re.fullmatch(r"[0-9a-f]{40}", meta.get("measured_at", "")):
                raise ValueError("Missing original discussion recording or its Git revision")
        if config.get("study") == "vigil.practice.v1" or name == "vigil-practice":
            from vigil_practice import CASES
            if (config.get("study") != "vigil.practice.v1" or name != "vigil-practice" or meta["status"] != "field"
                    or artifacts.digest(config["cases"]) != artifacts.digest(CASES)
                    or set(manifest["files_sha256"]) != {"config.json", "report.json"}):
                raise ValueError("Unexpected home game cohort")
            check_practice(config, report, manifest)
        if config.get("study") == "vigil.checks.v1":
            cases = config["cases"]
            if (not cases or report["checks"].keys() != cases.keys() or report["rooms"] != len(cases)
                    or report["guests"] != sum(c["seats"] for c in cases.values()) or report["affected_rooms"]
                    or config["runner"] != manifest["source_sha256"]["__main__"]
                    or config.get("table") != manifest["source_sha256"].get("play_vigil")):
                raise ValueError("Incomplete native checks or mismatched runner")
            vigil_results.digest(report["logs_sha256"])
        manifests[name], configs[name], reports[name] = manifest, config, report
    vigil_home_results.verify_crowd(entries, manifests, configs, reports)
    vigil_home_results.verify_delayed(entries, manifests, configs, reports)
    check_greetings(entries, manifests, configs, reports)
    return manifests, configs, reports, legacy


def check_logs(config, report, source, plan):
    expected = {"study": "vigil.logs.v1", "panel_sha256": source["config_sha256"],
                "cells_sha256": source["files_sha256"]["cells.json"]}
    n = len(plan["seeds"])
    counts = dict(rooms=n, guests=n * plan["seats"], affected_rooms=0, guest_errors=0, authority_errors=0)
    if (config != expected or report["groups"] != dict.fromkeys(plan["arms"], counts)
            or report["totals"] != {k: v * len(plan["arms"]) for k, v in counts.items()}):
        raise ValueError("Log audit differs from the scored games or reports a failure")
    vigil_results.digest(report["logs_sha256"])


def check_blocks(config, report, blocks, study, plan, source):
    if (config != {"study": study, "plan": plan, "scores": source}
            or set(blocks) != set(plan["arms"]) or set(report["arms"]) != set(blocks)):
        raise ValueError("Unrelated social analysis")
    for arm, samples in blocks.items():
        if samples.keys() != {str(k) for k in plan["seeds"]}:
            raise ValueError("Missing starting block")
        counts = Counter()
        for row in samples.values():
            counts.update({k: vigil_results.measured(v) for k, v in row.items()})
        saved = report["arms"][arm]["counts"]
        # Each original total and every published start are rounded separately.
        if (counts.keys() != saved.keys() or any(
                abs(vigil_results.measured(saved[k]) - v) > (len(samples) + 1) * .51e-6
                for k, v in counts.items())):
            raise ValueError(f"Counts disagree for {arm}")


def check_policies(root, label, cfg):
    """Reconcile model usage and bind each learned guide to its disjoint fit."""
    vigil_budget.audit(root / label, decisions=root / "counsel-v1")
    plan = cfg["panel"]
    if "opening_fit" in plan:
        if "team_fit" in plan:
            from vigil_steward import transfer
        else:
            from vigil_morning import transfer
        if transfer(root / "vigil-morning-fit", cfg["build"]) != plan:
            raise ValueError("First-job policy, training set or reserved test changed")
    for arm, spec in plan["arms"].items():
        if spec.get("guide") in vigil_budget.guides.FITTED:
            bundle = vigil_budget.guides.Bundle(spec["guide"], fitted=root / "vigil-social-fit",
                                                decisions=root / "counsel-v1", test=plan["seeds"],
                                                build=cfg["build"], seats=plan["seats"])
            if bundle.identity != cfg["guides"][arm]:
                raise ValueError("Unrelated fitted policy")


def check_panels(root, registry, manifests, configs, reports):
    linked, panels = set(), set()
    n = 0
    for name, companions in registry["panels"].items():
        if name not in vigil_results.EXTRA or "logs" not in companions or set(companions) - {*SIDECARS, "logs"}:
            raise ValueError("Unknown panel or missing audit")
        label = vigil_results.archive_name(name)
        panels.add(label)
        manifest, plan = manifests[label], configs[label]["panel"]
        check_policies(root, label, configs[label])
        source = manifest.get("source_manifest_sha256") or artifacts.checksum(root / label / "manifest.json")
        for kind, entry in companions.items():
            if entry in linked:
                raise ValueError("A companion cannot apply to two analyses")
            linked.add(entry)
            if kind == "logs":
                check_logs(configs[entry], reports[entry], manifest, plan)
            else:
                path = root / entry / "blocks.json"
                check_blocks(configs[entry], reports[entry], artifacts.read_json(path, 8_000_000),
                             SIDECARS[kind], plan, source)
        n += len(plan["arms"]) * len(plan["seeds"])
    for status, names in (("panel", panels), ("companion", linked)):
        expected = {k for k, meta in registry["archives"].items() if meta["status"] == status}
        if names != expected:
            raise ValueError("Incomplete panel inventory")
    return n


ANALYSES = ("horizons", "intentions", "overlap", "waiting", "findings", "coverage", "substitutions", "cutoff", "later",
            "spillover", "availability", "pauses", "whispers")
ANALYSIS_PREFIXES = tuple(f"vigil-{name}-" for name in ANALYSES)
ANALYSIS_STUDIES = frozenset(f"vigil.{name}.v1" for name in ANALYSES) | {
    "vigil.findings.v2", "vigil.coverage.v2", "vigil.coverage.v3"}


def check_analysis(root, registry, origin, configs, label):
    """Bind both parent archives and replay the released blocks without private logs."""
    import vigil_availability
    import vigil_coverage
    import vigil_cutoff
    import vigil_findings
    import vigil_horizons
    import vigil_later
    import vigil_pauses
    import vigil_spillover
    import vigil_substitutions
    import vigil_waiting
    import vigil_whispers

    if label == "vigil-findings":
        method, panel = "findings", "inquiry"
    elif label.startswith(ANALYSIS_PREFIXES) and label != "vigil-findings-inquiry":
        _, method, panel = label.split("-", 2)
    else:
        raise ValueError(f"Incorrect archive name for {label}")
    if panel not in registry["panels"]:
        raise ValueError(f"Unknown analysis or missing parent panel in {label}")
    scores = vigil_results.archive_name(panel)
    logs = registry["panels"][panel]["logs"]
    declared, overlap = method == "intentions", method == "overlap"
    trial = {"pauses": vigil_pauses, "findings": vigil_findings, "waiting": vigil_waiting, "coverage": vigil_coverage,
             "substitutions": vigil_substitutions, "cutoff": vigil_cutoff, "later": vigil_later,
             "spillover": vigil_spillover, "availability": vigil_availability, "whispers": vigil_whispers}.get(method)
    cfg = trial.design(panel) if trial else vigil_horizons.design(panel, declared, overlap)
    cfg.update(scores=origin(scores), logs=origin(logs))
    if artifacts.digest(cfg) != artifacts.digest(configs[label]):
        raise ValueError(f"Different design or parents for {label}")
    plan = vigil_results.Panel.model_validate(configs[scores]["panel"])
    blocks = artifacts.read_json(root / label / "blocks.json", 3_000_000)
    if method == "later":
        parent = "vigil-cutoff-" + panel
        cutoffs = {a: {s: row["cutoff"] for s, row in rows.items()} for a, rows in blocks.items()}
        if parent not in configs or artifacts.digest(cutoffs) != artifacts.digest(
                artifacts.read_json(root / parent / "blocks.json", 3_000_000)):
            raise ValueError("Late histories disagree with the released cutoff blocks")
    if trial:
        cells = artifacts.read_json(root / scores / "cells.json", 8_000_000)["values"]
        totals = artifacts.read_json(root / scores / "report.json", 8_000_000)["totals"]
        report = trial.calculate(panel, plan, blocks, cells, totals)
    else:
        report = vigil_horizons.summarize(panel, plan, blocks, declared, overlap)
    expected = dict(config_sha256=artifacts.digest(cfg), **report)
    if artifacts.digest(expected) != artifacts.digest(artifacts.read_json(root / label / "report.json", 8_000_000)):
        raise ValueError(f"Released blocks did not reproduce {label}")


def check_contacts(root, configs):
    """Validate each room and disallow counting the first capture as its own repeat."""
    contact_logs = set()
    for label in ("vigil-contact", "vigil-contact-repeat"):
        if label not in configs:
            continue
        import vigil_contact as trial
        cfg = configs[label]
        checks = artifacts.read_json(root / label / "report.json")["checks"]
        if (cfg != configs.get("vigil-contact") or set(cfg["profiles"]) != {"standard", "companion"}
                or len(set(cfg["profiles"].values())) != 2
                or cfg["study"] != "vigil.contact.v1" or cfg["cases"] != list(trial.CASES)
                or set(checks) != set(trial.CASES) or cfg["channels"] != "personal"
                or cfg["window"] != trial.companion.WINDOW or cfg["cap"] != trial.contact.CAP
                or cfg["seed"] != trial.SEED or cfg["seats"] != 4):
            raise ValueError("Incomplete contact comparison")
        for sha in cfg["profiles"].values():
            vigil_results.digest(sha)
        for case, result in checks.items():
            vigil_results.digest(result["logs"])
            if result["logs"] in contact_logs:
                raise ValueError("Reused native logs in the contact comparison")
            contact_logs.add(result["logs"])
            trial.validate(case, result)


def check_derived(root, registry, manifests, configs):
    def origin(label):
        return manifests[label].get("source_manifest_sha256") or artifacts.checksum(root / label / "manifest.json")
    if vigil_retrain.reference(root / "vigil-social-fit")[0] != configs["vigil-transitions"]:
        raise ValueError("Transition records for a different training set")
    if "vigil-frames" in configs:
        from vigil_readability import combine, verified
        combine(verified(root / "vigil-frames-before"), verified(root / "vigil-frames"))
    if "vigil-stops" in configs:
        from vigil_stops import verify_blocks
        verify_blocks(configs["vigil-stops"], artifacts.read_json(root / "vigil-stops/report.json"))
    check_contacts(root, configs)
    for key, config in configs.items():
        if config.get("study") in ("vigil.motion.v1", "vigil.motion.v2"):
            import vigil_motion
            vigil_motion.verify_blocks(config, artifacts.read_json(root / key / "report.json"))
    for label, split in (("vigil-morning-pilot", "pilot"), ("vigil-morning-fit", "train")):
        if label in configs:
            import vigil_morning
            design = artifacts.read_json(BASE / "experiments/vigil-morning/plan.json")
            if configs[label]["plan"] != design or configs[label]["split"] != split:
                raise ValueError("Incorrect reserved starts for first-job evaluation")
            vigil_morning.verify(root / label)
    label = "vigil-partners"
    if label in configs:
        import vigil_partners
        cfg = vigil_partners.inputs(root, registry["panels"])
        blocks = artifacts.read_json(root / label / "blocks.json")
        result = vigil_partners.report(root, registry["panels"], blocks)
        expected = dict(config_sha256=artifacts.digest(cfg), **result)
        if configs[label] != cfg or expected != artifacts.read_json(root / label / "report.json"):
            raise ValueError("Partner movements did not reproduce")
    label = "vigil-aid-waits"
    if label in configs:
        import vigil_aid_waits
        cfg = vigil_aid_waits.inputs(root, registry["panels"])
        blocks = artifacts.read_json(root / label / "blocks.json")
        expected = dict(config_sha256=artifacts.digest(cfg), panels=vigil_aid_waits.report(root, blocks))
        if configs[label] != cfg or expected != artifacts.read_json(root / label / "report.json"):
            raise ValueError("Inconsistent aid timings across social panels")
    import vigil_recipients
    for group in vigil_recipients.GROUPS:
        label = "vigil-recipients-" + group
        if label in configs:
            cfg = vigil_recipients.inputs(root, registry["panels"], group)
            blocks = artifacts.read_json(root / label / "blocks.json")
            expected = dict(config_sha256=artifacts.digest(cfg), **vigil_recipients.report(root, group, blocks))
            if cfg != configs[label] or artifacts.digest(expected) != artifacts.digest(
                    artifacts.read_json(root / label / "report.json")):
                raise ValueError("Inconsistent treatment target audit")
    label = "vigil-retreat"
    if label in configs:
        import vigil_retreat
        cfg = vigil_retreat.inputs(root, registry["panels"])
        blocks = artifacts.read_json(root / label / "blocks.json")
        expected = dict(config_sha256=artifacts.digest(cfg), **vigil_retreat.report(root, blocks))
        if configs[label] != cfg or expected != artifacts.read_json(root / label / "report.json"):
            raise ValueError("Inconsistent approaches and retreats")
    label = "vigil-route-followthrough"
    if label in configs:
        import vigil_followthrough
        cfg = configs[label]
        key = "vigil-routes"
        if cfg != dict(study=vigil_followthrough.STUDY, scores=origin(key),
                       logs=origin(registry["panels"]["routes"]["logs"])):
            raise ValueError("Mismatched route follow-through inputs")
        plan = vigil_results.Panel.model_validate(configs[key]["panel"])
        blocks = artifacts.read_json(root / label / "blocks.json")
        cells = artifacts.read_json(root / key / "cells.json", 8_000_000)["values"]
        result = vigil_followthrough.report(plan, blocks, cells)
        if dict(config_sha256=artifacts.digest(cfg), **result) != artifacts.read_json(root / label / "report.json"):
            raise ValueError("Route follow-through did not reproduce")
    for panel in ("live", "families-live"):
        label = "vigil-position-" + panel
        if label not in configs:
            continue
        import vigil_position
        key = vigil_results.archive_name(panel)
        cfg = dict(study=vigil_position.STUDY, scores=origin(key), logs=origin(registry["panels"][panel]["logs"]),
                   order=artifacts.digest(vigil_position.vigil_guides.first_table()))
        plan = vigil_results.Panel.model_validate(configs[key]["panel"])
        blocks = artifacts.read_json(root / label / "blocks.json")
        totals = artifacts.read_json(root / key / "report.json", 8_000_000)["totals"]
        result = vigil_position.report(plan, blocks, totals)
        if (cfg != configs[label] or dict(config_sha256=artifacts.digest(cfg), **result)
                != artifacts.read_json(root / label / "report.json")):
            raise ValueError("Position audit did not reproduce")
    for label, panel in (("vigil-choices", "agents"), ("vigil-transfer-choices", "transfer")):
        if label not in configs:
            continue
        from vigil_choices import report as attribute
        cfg = configs[label]
        key = "vigil-" + panel
        expected = dict(study="vigil.choices.v1", scores=origin(key),
                        logs=origin(registry["panels"][panel]["logs"]),
                        transitions=manifests["vigil-transitions"]["files_sha256"]["report.json"])
        if cfg != expected:
            raise ValueError("Mismatched policy attribution inputs")
        plan = vigil_results.Panel.model_validate(configs[key]["panel"])
        blocks = artifacts.read_json(root / label / "blocks.json")
        for group in blocks.values():
            if group.keys() != {str(s) for s in plan.seeds}:
                raise ValueError("Unexpected policy attribution samples")
        records = {a: {int(s): d for s, d in v.items()} for a, v in blocks.items()}
        scores = artifacts.read_json(root / key / "report.json", 8_000_000)
        result = attribute(plan, records, scores["totals"])
        if dict(config_sha256=artifacts.digest(cfg), **result) != artifacts.read_json(root / label / "report.json"):
            raise ValueError("Policy attribution did not reproduce")
    design = artifacts.read_json(BASE / "experiments/vigil-social/claims.json")
    for label, config in configs.items():
        if label == "vigil-findings" or label.startswith(ANALYSIS_PREFIXES) or config.get("study") in ANALYSIS_STUDIES:
            check_analysis(root, registry, origin, configs, label)
        if label.startswith("vigil-corroboration-"):
            from vigil_corroboration import config as expected_guard
            if config != expected_guard(label.removeprefix("vigil-corroboration-"), root):
                raise ValueError("Unrelated abstention study")
        if label.startswith("vigil-expression-"):
            panel = label.removeprefix("vigil-expression-")
            scores = vigil_results.archive_name(panel)
            logs = registry["panels"][panel]["logs"]
            plan = configs[scores]["panel"]
            if config != dict(study="vigil.expression.v1", panel=panel, scores=origin(scores), logs=origin(logs),
                              rooms=len(plan["seeds"]) * len(plan["arms"])):
                raise ValueError("Unrelated speech counts")
        if not label.startswith("vigil-claims-"):
            continue
        is_fit = label == "vigil-claims-fit"
        panel = design["fit_panel"] if is_fit else label.removeprefix("vigil-claims-")
        inputs = registry["panels"][panel]
        scores = vigil_results.archive_name(panel)
        plan = configs[scores]["panel"]
        expected = dict(study="vigil.claims.fit.v1" if is_fit else "vigil.claims.test.v1",
                        design=design, panel=panel, seeds=plan["seeds"], arms=sorted(plan["arms"]),
                        scores=origin(scores), logs=origin(inputs["logs"]))
        if not is_fit:
            expected.update(training=origin("vigil-claims-fit"))
        if config != expected:
            raise ValueError(f"Unrelated witness sample in {label}")


def verify(docs=DOCS, *, history=False):
    registry = artifacts.read_json(docs / "evidence.json")
    root = docs / "results"
    manifests, configs, reports, legacy = inventory(root, registry)
    if configs["vigil-history-logs"] != artifacts.read_json(BASE / "experiments/vigil-social/history.json"):
        raise ValueError("Historical audit is missing launch groups")
    games = check_panels(root, registry, manifests, configs, reports)
    check_derived(root, registry, manifests, configs)
    if vigil_results.render(root) != (docs / "explorer/studies.js").read_bytes():
        raise ValueError("Stale viewer. Regenerate with scripts/vigil_results.py")
    summary = dict(archives=len(manifests), diagnostics=legacy, games=games,
                   files=sum(len(m["files_sha256"]) for m in manifests.values()),
                   omitted=sum(len(m.get("omitted_sha256", {})) for m in manifests.values()),
                   status=dict(Counter(meta["status"] for meta in registry["archives"].values())))
    if history:
        entries = dict(registry["archives"])
        sources, inputs = dict(manifests), dict(configs)
        for name, meta in registry["archives"].items():
            if "measured_at" in meta:
                label = name + "/measurement"
                entries[label] = dict(code=meta["measured_at"], entry=meta["entry"], status=meta["status"])
                sources[label] = artifacts.read_json(root / name / "measurement.json")
                inputs[label] = configs[name]
        summary["git"] = research_sources.check(entries, sources, inputs)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="also compare source hashes with local Git objects")
    print(verify(history=parser.parse_args().history))
