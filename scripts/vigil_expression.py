"""Replay phrasing on anonymous delivery patterns from the two fixed vocal cohorts."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import sys

from actor_research import artifacts
from actor_vigil import dialogue
import verify_research
import vigil_audit
import vigil_debrief
import vigil_matrix


STUDY = "vigil.expression.v1"
NAMES = ("channels", "agents")
PLANS = Path(__file__).resolve().parents[1] / "experiments/vigil-social"
# A speaker can send up to nine local and four council lines per day.
VOICES = {"call", "talk", "aside", "whisper", "council"}


def collect(people, _memory=None):
    """Match validated self-echoes and count actual receipts independently per listener."""
    roster = sorted(p["ref"] for p in people)
    if len(set(roster)) != len(roster) or len(roster) != 4:
        raise ValueError("Expected four independent seats")
    offered, groups = defaultdict(list), defaultdict(Counter)
    for owner in people:
        rank = roster.index(owner["ref"])
        events = owner["events"]
        said = [u for u in owner["speech"] if u["status"] == "succeeded"]
        echoed = [e for e in events if e["echo"]]
        if len(echoed) != len(said):
            raise ValueError("Missing self-echo")
        last_injury = 0
        for u, echo in zip(said, echoed, strict=True):
            intent, day, voice = u["choice"], u["day"], u["voice"]
            if (voice not in VOICES or intent not in dialogue.SAYINGS or u.get("alternate")
                    or u["revision"] >= echo["revision"]
                    or intent == "alarm" and (voice != "call" or u["target"])
                    or (echo["source"], echo["day"], echo["intent"], echo["voice"], echo["target"])
                    != (owner["ref"], day, intent, voice, u["target"])):
                raise ValueError("Not a canonical outgoing utterance")
            if intent == "alarm":
                injury = u.get("trigger")
                if (u.get("topic") != "wounded" or type(injury) is not int or injury <= last_injury):
                    raise ValueError("Repeat alarm without a new observed injury")
                last_injury = injury
            # Exactly b.sent[intent] at the pre-proposal revision in both builds.
            prior = sum(e["revision"] <= u["revision"] and e["day"] == day and e["intent"] == intent
                        for e in echoed)
            key = (day, voice == "council", intent)
            offered[key, rank].append(prior)
            groups["room", None, key][rank] += 1
        for e in events:
            if e["echo"] or e["voice"] not in VOICES or e["source"] not in roster:
                continue
            if e["source"] == owner["ref"]:
                raise ValueError("Owner speech cannot be a neighbour receipt")
            key = (e["day"], e["voice"] == "council", e["intent"])
            groups["listener", owner["ref"], key][roster.index(e["source"])] += 1

    # Keep no match links, names, recipients, targets, locations or roles.
    # The day adds a common rotation and therefore cannot affect equality.
    hist = Counter()
    for (space, _, key), sources in groups.items():
        profile = tuple((i, tuple(offered[key, i]), n) for i, n in sorted(sources.items()))
        hist[space, key[1], key[2], profile] += 1
    return hist


def bounds(council, intent, profile):
    """Identifiable range of collisions over all subsets actually heard.

    If a bystander missed some cries, receipt numbers in the two private
    ledgers cannot disambiguate them. Combine possible sets of slots instead
    of aligning participant clocks or guessing that the earliest was heard.
    """
    legacy, current = {frozenset()}, {frozenset()}
    count, seen = 0, set()
    for seat, prior, delivered in profile:
        if (type(seat) is not int or seat not in range(4) or seat in seen or type(delivered) is not int
                or not 1 <= delivered <= len(prior) <= 9
                or any(type(p) is not int or not 0 <= p <= 12 for p in prior)
                or len(set(prior)) != len(prior)
                or len(prior) > 1 and (intent != "alarm" or council)):
            raise ValueError("Unexpected exposure pattern")
        seen.add(seat)
        count += delivered
        before = [(seat + 1 + p) % len(dialogue.SAYINGS[intent]) for p in prior]
        after = [dialogue.public_form(intent, seat, 1, council, p) for p in prior]
        def combine(previous, slots):
            options = {frozenset(xs) for xs in combinations(slots, delivered)}
            return {a | b for a in previous for b in options}
        legacy, current = combine(legacy, before), combine(current, after)
    if not count:
        raise ValueError("Empty listener group")
    result = dict(lines=count, shared_intent=count - 1)
    for label, options in (("legacy", legacy), ("public", current)):
        repeats = [count - len(pattern) for pattern in options]
        result[label + "_min"] = min(repeats)
        result[label + "_max"] = max(repeats)
    return result


def repeated_by(records):
    """Partition extra lines within an intent group without inferring who spoke first.

    One first use per speaker leaves n-1 extra speakers and the remaining
    lines are repeated uses by those same speakers. No token or name match.
    """
    totals = defaultdict(Counter)
    for space, council, intent, profile, n in records:
        counts = bounds(council, intent, profile)
        same = counts["lines"] - len(profile)
        totals[space].update(other_speakers=(len(profile) - 1) * n, same_speaker=same * n,
                             same_speaker_alarm=same * n if intent == "alarm" else 0)
    return totals


def compare(records):
    totals = defaultdict(Counter)
    for space, council, intent, profile, n in records:
        if (space not in ("room", "listener") or type(council) is not bool or intent not in dialogue.SAYINGS
                or type(n) is not int or n <= 0 or space == "room" and any(len(p) != k for _, p, k in profile)):
            raise ValueError("Invalid exposure histogram")
        result = {k: v * n for k, v in bounds(council, intent, profile).items()}
        for field in ("all", "council" if council else "street",
                      "formal" if intent == "accuse" else "variable", "intent_" + intent):
            totals[space, field].update(result)
    if not totals:
        raise ValueError("No evidence")
    return {s: {k: dict(t) for (a, k), t in totals.items() if a == s} for s in ("listener", "room")}


def registered(panel):
    if panel not in NAMES:
        raise ValueError("Only two cohorts have the baseline form contract")
    return vigil_matrix.Panel.model_validate(artifacts.read_json(PLANS / f"{panel}.json"))


def save(output, cfg, records):
    panel = registered(cfg["panel"])
    if cfg["study"] != STUDY or cfg["rooms"] != len(panel.arms) * len(panel.seeds):
        raise ValueError("Different cohort")
    summary = compare(records)
    sources = repeated_by(records)
    for space, values in summary.items():
        if sources[space]["same_speaker"] + sources[space]["other_speakers"] != values["all"]["shared_intent"]:
            raise ValueError("Unreconciled repeat totals")
    run = artifacts.Run(output, cfg)
    artifacts.save(output / "patterns.json", records)
    run.finish(dict(config_sha256=run.config, **summary),
               [sys.modules[__name__], dialogue, artifacts, vigil_audit, verify_research, vigil_debrief, vigil_matrix])
    artifacts.verify(output)
    for space, values in summary.items():
        print(space, values["all"], dict(sources[space]))


def execute(panel, root, scores, logs, output):
    conditions = registered(panel)
    audit = vigil_audit.audited_panel(root, scores, logs, conditions)
    checked, inputs = vigil_debrief.samples(root, scores, collect)
    if checked != conditions:
        raise ValueError("Unexpected panel")
    counts = Counter()
    for seed, name in checked.order():
        counts.update(inputs[name][seed])
    source = artifacts.verify(scores).get("source_manifest_sha256") or artifacts.checksum(scores / "manifest.json")
    cfg = dict(study=STUDY, panel=panel, scores=source, logs=audit, rooms=len(checked.arms) * len(checked.seeds))
    save(output, cfg, [[*row, n] for row, n in sorted(counts.items())])


def replay(path, output):
    if "patterns.json" not in artifacts.verify(path)["files_sha256"]:
        raise ValueError("Missing anonymous exposure patterns")
    save(output, artifacts.read_json(path / "config.json"), artifacts.read_json(path / "patterns.json"))
    artifacts.match(path, output, include=("patterns.json",))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(required=True)
    study = action.add_parser("measure")
    study.add_argument("--panel", choices=NAMES, required=True)
    for key in ("root", "scores", "logs", "output"):
        study.add_argument("--" + key, type=Path, required=True)
    study.set_defaults(run=execute)
    back = action.add_parser("replay")
    back.add_argument("--path", type=Path, required=True)
    back.add_argument("--output", type=Path, required=True)
    back.set_defaults(run=replay)
    options = vars(parser.parse_args())
    options.pop("run")(**options)
