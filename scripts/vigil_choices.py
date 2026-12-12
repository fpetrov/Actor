"""Replay the policy source of every logged advisory choice in the agent and transfer panels."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from actor_research import artifacts as files, strategy
from actor_vigil import counsel, social_learning as learn
import vigil_audit
import vigil_debrief
import vigil_guides
import vigil_matrix


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/research/results"


def checked_seat(policy, player, stable):
    """Distinguish a matching default, a deliberate silence, and a confirmed operation."""
    advisor, sources = policy
    counters = defaultdict(Counter)
    last = 0
    for row in player["advice"]:
        key, labels = row["key"], tuple(row["labels"])
        default, revision = row["default"], row["revision"]
        if (not learn.allowed(key, labels) or default not in labels or type(revision) is not int
                or revision <= last or len(advisor.decisions) >= 64):
            raise ValueError("Unexpected mask or order")
        last = revision
        before = sources.copy()
        proposal = advisor.select(key, labels, default, revision)
        source, = (sources - before).elements()
        if row["action"] != proposal:
            raise ValueError("Recorded proposal differs from seeded replay")
        selected = proposal if proposal is not None else default
        changed = selected != default
        label = "q_stable" if source == "q" and key in stable else "q_sensitive" if source == "q" else source
        c = counters[label]
        c["decisions"] += 1
        c["changed"] += changed
        if key.startswith("vote_"):
            c["votes"] += 1
            c["changed_votes"] += changed
            receipts = [event for event in player["actions"] if event["goal"] == "vote"
                        and event["revision"] == revision and event["ok"]]
            if len(receipts) > 1 or (receipts and bool(receipts[0]["target"]) == (selected == "abstain")):
                raise ValueError("Inconsistent vote receipt")
            c["vote_receipts"] += bool(receipts)
            c["changed_vote_receipts"] += bool(receipts) and changed
        else:
            matches = [s for s in player["speech"] if s["revision"] == revision]
            if len(matches) != 1:
                raise ValueError("Missing speech decision")
            send, = matches
            if (tuple(send["options"]) != labels or default != labels[0] or send["choice"] != selected
                    or send["source"] != ("rules" if proposal is None else "policy")
                    or selected == "silence" and send["status"] != "withheld"):
                raise ValueError("Speech decision does not match the policy")
            c["silence"] += selected == "silence"
            c["changed_to_silence"] += changed and selected == "silence"
            c["changed_sent"] += changed and send["status"] == "succeeded"
    if dict(sources) != player["sources"]:
        raise ValueError("Attribution differs from replay")
    return counters


def pooled(records):
    result = defaultdict(Counter)
    for record in records:
        for k, v in record.items():
            result[k].update(v)
    return {k: dict(v) for k, v in sorted(result.items())}


def report(plan, records, totals):
    if records.keys() != plan.arms.keys():
        raise ValueError("Missing study arm")
    arms = {}
    for name, points in records.items():
        if set(points) != set(plan.seeds):
            raise ValueError("Mismatched blocks")
        arms[name] = pooled(points.values())
        counts = totals[name]["counts"]
        all_sources = Counter()
        flat = Counter()
        for key, row in arms[name].items():
            all_sources["selected_" + ("q" if key in ("q_stable", "q_sensitive") else key)] += row["decisions"]
            flat.update(row)
        if (flat["decisions"] != counts.get("advised", 0)
                or flat["changed"] != counts.get("altered", 0)
                or flat["changed_votes"] != counts.get("ballot_changes", 0)
                or dict(all_sources) != {k: v for k, v in counts.items() if k.startswith("selected_") and v}):
            raise ValueError("Totals disagree with the original score")
    return dict(arms=arms, combined=pooled(arms.values()))


def execute(root, scores, logs, output, panel="agents"):
    if panel not in ("agents", "transfer"):
        raise ValueError("Unexpected policy experiment")
    plan = vigil_matrix.Panel.model_validate(files.read_json(ROOT / "experiments/vigil-social" / f"{panel}.json"))
    audit = vigil_audit.audited_panel(root, scores, logs, plan)
    decisions, fit, transitions = (DATA / n for n in ("counsel-v1", "vigil-social-fit", "vigil-transitions"))
    stable = files.read_json(transitions / "report.json")["stable"]
    cfg = files.read_json(scores / "config.json")
    bundles = {name: vigil_guides.Bundle(spec.guide, decisions=decisions, fitted=fit, seats=plan.seats,
                                         test=plan.seeds, build=cfg["build"]) for name, spec in plan.arms.items()}
    if {a: b.identity for a, b in bundles.items()} != cfg["guides"]:
        raise ValueError("Changed training or teacher setup")

    def examine(seed, name, players, _cfg):
        index = plan.seeds.index(seed)
        return pooled(checked_seat(bundles[name].seat(index, i), p, stable) for i, p in enumerate(players))

    _, blocks = vigil_debrief.blocks(root, scores, examine)
    totals = files.read_json(scores / "report.json", 8_000_000)["totals"]
    result = report(plan, blocks, totals)
    source = files.verify(scores).get("source_manifest_sha256") or files.checksum(scores / "manifest.json")
    run = files.Run(output, dict(study="vigil.choices.v1", scores=source, logs=audit,
                                 transitions=files.verify(transitions)["files_sha256"]["report.json"]))
    files.save(output / "blocks.json", blocks)
    run.finish(dict(config_sha256=run.config, **result),
               [sys.modules[__name__], vigil_audit, vigil_debrief, vigil_guides, vigil_matrix,
                strategy, counsel, learn, files])
    files.verify(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", choices=("agents", "transfer"), default="agents")
    for flag in ("root", "scores", "logs", "output"):
        p.add_argument("--" + flag, type=Path, required=True)
    execute(**vars(p.parse_args()))
