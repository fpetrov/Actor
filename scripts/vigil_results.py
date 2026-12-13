"""Build a local exploration table from complete, public, paired native panels."""
from __future__ import annotations

import argparse
from collections.abc import Mapping
import json
import math
from pathlib import Path
import re

from actor_research import artifacts, council_time, stats, visits
from vigil_matrix import Panel
import vigil_roles

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "research"
PLANS = ROOT / "experiments" / "vigil-social"

# Only these quantities can enter a browser. No generic copy of a report,
# participant record, room path, prompt, receipt, name, or player utterance.
COMMON = ("village_win", "belief_brier", "civilian_survival", "correct_ballots_per_civilian",
          "initiated", "lines", "overheard_used", "agreements", "orders", "rescues", "work_share")
EXTRA = {
    "channels": (),
    "agents": ("alternatives", "adjusted_ballots"),
    "live": ("live_tokens", "speech_changes"),
    "warnings": ("alert_heard", "alert_exposed", "alert_wait_s", "night_approaches", "night_cancelled",
                 "night_turns", "turn_s", "turned_back", "night_confirmations", "night_refuges",
                 "successful_rescues", "unsuccessful_aid", "approach_s", "no_goal_share"),
    "families-live": ("nonfirst", "local_lines", "speech_changes", "model_requested", "model_accepted",
                      "model_expired", "worker_computed", "live_tokens", "worker_cached_input_tokens",
                      "startup_s"),
    "standby": ("night_ready", "near_at_ring", "early_aid", "night_seen", "ring_seen", "ring_unlocated",
                "caller_near", "standby_arrived", "backup_selected", "sponsors", "sponsor_near",
                "wait_delegate", "convened", "bell_assigned_calls", "bell_backup_calls", "extra_call_attempts"),
    "coordination": ("confirmed_per_minute", "retired_share", "no_goal_share", "mean_longest_rest",
                     "audience_forecasts", "avoided", "covert_claims"),
    "routes": ("confirmed_per_minute", "interruptions", "successful_attacks", "civilian_retried",
               "marked_retried", "civilian_recovery_s", "civilian_waiting_s"),
    "inquiry": ("mirror_before_vote", "mirrors", "mirror_checks", "mirror_coins", "mirror_marks",
                "mirror_clear", "mirror_unconfirmed", "mirror_unchanged"),
    "professions": ("different_first", "first_offers", "component_offers", "component_cards", "funding_cards",
                    "direct_unavailable", "cheaper_than_visits", "late_offers", "direct_attempts",
                    "recipe_attempts", "ingredient_attempts", "cancelled_to_vote", "mirrors", "mirror_coins",
                    "mirror_before_vote"),
    "reword": ("first_questions", "not_understood", "repeats", "recovered", "answered_questions",
               "pledges", "listening_s"),
    "care": ("successful_rescues", "patient_visits", "overlap_visits", "resident_rescues",
             "player_rescues", "unsuccessful_aid", "offers_spoken", "backup_wait_s"),
    "response": ("successful_rescues", "unsuccessful_aid", "aid_unconfirmed_s", "aid_confirmed_s",
                 "aid_timeouts", "aid_unseen", "aid_recovered", "aid_unconfirmed_spend",
                 "approach_changed", "approach_changed_s", "approach_s"),
    "timing": ("mistaken_ballots_per_civilian", "abstentions_per_civilian", "marked_switches"),
    "witness": ("controlled_correct", "controlled_mistakes", "controlled_abstain", "correct_exile",
                "witness_eligible", "witness_supported", "witness_proposed_wrong", "witness_applied",
                "witness_gained", "witness_lost", "witness_missing"),
    "transfer": ("mistaken_ballots_per_civilian", "abstentions_per_civilian", "alternatives", "adjusted_ballots"),
    "morning": ("opening_choices", "morning_ready_s", "morning_work_s", "morning_kit_s"),
    "verdict": ("resident_correct", "resident_mistakes", "resident_abstain", "correct_exile",
                "innocent_exile", "one_switch", "outvoted", "ready_at_loss"),
    "sharing": ("successful_rescues", "stock_pairs", "talk_pairs", "close_pairs", "spare_calls",
                "lay_replies", "matched_exchanges", "subsequent_help", "exchange_private",
                "exchange_overheard", "marked_overheard", "exchange_wait_s"),
}
EXTRA["verdict-minute"] = (*EXTRA["verdict"], *council_time.METRICS)
EXTRA["visits"] = ("covert_claims", *visits.METRICS)
EXTRA["steward"] = (*EXTRA["morning"], "opening_purchases")


def measured(value):
    if type(value) not in (float, int) or not -1e9 < value < 1e9 or not math.isfinite(value):
        raise ValueError("Expected a finite scalar")
    return value


def digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Invalid provenance digest")
    return value


def check_blocks(plan, cells, report):
    seeds = [str(s) for s in plan.seeds]
    ref, arms = plan.reference, list(plan.arms)
    keys = {f"{s}-{a}" for s in seeds for a in arms}
    if (not isinstance(cells, Mapping) or keys != cells["manifest_sha256"].keys()
            or set(seeds) != cells["starts"].keys() or set(arms) != cells["values"].keys()
            or set(arms) != report["totals"].keys() or set(arms) - {ref} != report["paired"].keys()):
        raise ValueError("Incomplete or unexpected comparison")
    for field in ("manifest_sha256", "starts"):
        for v in cells[field].values():
            digest(v)
    if "repeat" in plan.arms:
        if ref == "repeat" or plan.arms["repeat"] != plan.arms[ref]:
            raise ValueError("Expected an identical repeat of the reference arm")
        controls = [cells["manifest_sha256"][f"{s}-{a}"] for s in seeds for a in (ref, "repeat")]
        if len(set(controls)) != len(controls):
            raise ValueError("A repeated control needs its own room record")
    for arm in arms:
        if (report["totals"][arm]["counts"]["games"] != len(seeds)
                or set(seeds) != cells["values"][arm].keys()):
            raise ValueError("Mismatched starting blocks")
    return seeds, ref, arms


def project(name, plan, cells, report):
    """Independently reconstruct the means and intervals before export."""
    seeds, ref, arms = check_blocks(plan, cells, report)
    out = {}
    for metric in COMMON + EXTRA[name]:
        samples = {arm: {int(s): measured(cells["values"][arm][s][metric]) for s in seeds}
                   for arm in arms}
        values = {}
        for arm, sample in samples.items():
            row = {"points": list(sample.values())}
            if arm != ref:
                stored = report["paired"][arm][metric]
                check = stats.paired(sample, samples[ref])
                # Each published cell and the stored comparison were rounded
                # separately to six decimal places after the original estimate.
                ci = [measured(x) for x in stored["ci95"]]
                delta = measured(stored["delta"])
                if (stored["blocks"] != len(seeds) or len(ci) != 2 or ci[0] > ci[1]
                        or abs(delta - check["delta"]) > 1.51e-6
                        or any(abs(x - y) > 1.51e-6 for x, y in zip(ci, check["ci95"], strict=True))):
                    raise ValueError("Inconsistent paired contrast")
                row.update(ci=ci, delta=delta)
            values[arm] = row
        out[metric] = values
    return dict(reference=ref, arms=arms, seeds=plan.seeds, seats=plan.seats, metrics=out)


def archive_name(name):
    # vigil-reword is already the reserved archive of reformulated phrases.
    return "vigil-" + name + ("-panel" if name == "reword" else "")


def log_name(name):
    return {"agents": "vigil-agent-logs", "channels": "vigil-channel-logs"}.get(name, archive_name(name) + "-logs")


def include_cutoff(root, name, plan, manifest, cells, report, result):
    """Attach only fully observed comparisons tied to this exact score and native log archive."""
    import vigil_cutoff
    archive = "vigil-cutoff-" + name
    folder = root / archive
    if not folder.exists():
        return
    meta = artifacts.verify(folder)
    logs = artifacts.verify(root / log_name(name))
    cfg = dict(**vigil_cutoff.design(name), scores=manifest["source_manifest_sha256"],
               logs=logs["source_manifest_sha256"])
    if ("blocks.json" not in meta["files_sha256"] or artifacts.digest(cfg) != meta["config_sha256"]):
        raise ValueError("Stale belief comparison or incomplete observations")
    raw = artifacts.read_json(folder / "blocks.json", 3_000_000)
    computed = vigil_cutoff.calculate(name, plan, raw, cells["values"], report["totals"])
    expected = dict(config_sha256=meta["config_sha256"], **computed)
    if artifacts.digest(expected) != artifacts.digest(artifacts.read_json(folder / "report.json")):
        raise ValueError("The decision-time comparison did not reproduce")
    if computed["complete"]:
        result["metrics"].update(computed["metrics"])
        result["cutoff"] = dict(archive=archive, config=meta["config_sha256"], metrics=vigil_cutoff.METRICS)


def read_panel(root, name):
    folder = root / archive_name(name)
    if folder.is_symlink():
        raise ValueError("Use an ordinary score folder")
    manifest = artifacts.verify(folder)
    if "cells.json" not in manifest["files_sha256"]:
        raise ValueError("The verified archive has no public cells")
    cfg = artifacts.read_json(folder / "config.json")
    plan = Panel.model_validate(artifacts.read_json(PLANS / (name + ".json")))
    report = artifacts.read_json(folder / "report.json", 8_000_000)
    if (report["config_sha256"] != manifest["config_sha256"]
            or Panel.model_validate(cfg["panel"]) != plan):
        raise ValueError("The archived treatments differ from the protocol")
    cells = artifacts.read_json(folder / "cells.json", 8_000_000)
    result = project(name, plan, cells, report)
    result["roles"] = vigil_roles.read(root, archive_name(name), plan, manifest["source_manifest_sha256"],
                                       cells["values"], report["totals"])
    include_cutoff(root, name, plan, manifest, cells, report, result)
    result.update(config=digest(manifest["config_sha256"]), assembly=digest(cfg["build"]["assembly"]),
                  archive=archive_name(name))
    return result


def render(root):
    panels = {k: read_panel(root, k) for k in EXTRA if (root / archive_name(k)).exists()}
    if not panels:
        raise ValueError("No complete native comparison")
    data = json.dumps(panels, separators=(",", ":"), allow_nan=False, ensure_ascii=True)
    return ("// Generated by scripts/vigil_results.py from verified public scores.\n"
            "window.VIGIL_STUDIES=" + data.replace("<", "\\u003c") + ";\n").encode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=DOCS / "results")
    parser.add_argument("--check", action="store_true", help="compare with the committed data without writing")
    args = parser.parse_args()
    path = DOCS / "explorer" / "studies.js"
    data = render(args.results)
    if args.check:
        if data != path.read_bytes():
            parser.error("Regenerate the viewer after archiving the completed experiments")
    else:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    print(f"Verified {len(data)} bytes of paired scores")
