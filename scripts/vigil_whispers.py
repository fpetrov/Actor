"""Replay a whisper recipient's first ballot without one privately heard allegation.

This is an offline sensitivity analysis of the evidence model. Keep subsequent
observations fixed, including any reactions to the allegation. No change to
a player's actions or another player's knowledge can be inferred from it.
"""
from __future__ import annotations

from collections import Counter
from math import isclose
import sys

from actor_research import perspectives
from actor_vigil import dialogue, events, social_memory
import vigil_analysis


PANELS = ("visits",)
CANDIDATES = ("none", "speaker", "subject", "other")
STAGES = ("before", "after", "at_vote", "omitted", "ballot")
SHIFTS = ("lower", "equal", "higher")
OPTIONS = {**dict.fromkeys(STAGES, CANDIDATES), "prior_report": ("yes", "no"),
           "council_repeat": ("yes", "no"),
           "subject_risk": SHIFTS, "vote_error": SHIFTS}


def design(panel):
    if panel not in PANELS:
        raise ValueError("Only the listener search records this intervention")
    return dict(study="vigil.whispers.v1", panel=panel, day=1, exploratory=True,
                audience="intended_listener", remove="one_confirmed_report",
                freeze="all_other_receipts_through_confirmed_vote")


def change(value, baseline):
    if isclose(value, baseline, abs_tol=1e-8, rel_tol=0):
        return "equal"
    return "higher" if value > baseline else "lower"


def collect(_seed, _name, players, cfg):
    people = {p["ref"]: p for p in players}
    marked = [p for p in players if p["summary"]["role"] in ("werewolf", "vampire")]
    if (len(people) != len(players) or len(people) != cfg["seats"] or len(people) != 4
            or len(marked) != 1 or sum(p["summary"]["role"] == "villager" for p in players) != 3
            or cfg["memory"] != "evidence"):
        raise ValueError("Require the complete evidence panel")
    owner, = marked
    speaker = owner["ref"]
    offers = [a for a in owner["speech"] if a["topic"] == "covert" and a["day"] == 1]
    if len(offers) > 1:
        raise ValueError("Duplicate covert offer")
    if not offers or offers[0]["status"] != "succeeded":
        return {}
    offer, = offers
    listener, subject = offer["target"], offer["subject"]
    if (len({speaker, listener, subject}) != 3 or listener not in people or subject not in people
            or offer["voice"] not in ("whisper", "aside") or offer["choice"] != "report"
            or offer["phase"] != "day"):
        raise ValueError("Invalid covert report")
    p = people[listener]
    votes = [a for a in p["actions"] if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
    hits = [e for e in p["events"] if e["day"] == 1 and e["phase"] == "day"
            and e["voice"] == offer["voice"] and e["source"] == speaker and e["target"] == listener
            and e["intent"] == "report" and e["subject"] == subject]
    if len(hits) != 1 or len(votes) != 1 or p["evicted"]:
        raise ValueError("Need one listener receipt and one complete ballot history")
    hit, = hits
    vote, = votes
    if vote["phase"] != "voting" or hit["revision"] >= vote["revision"]:
        raise ValueError("Receipt must precede the ballot")
    seen = [e for e in p["events"] if e["revision"] <= vote["revision"]]
    if any(e["number"] != i or e["day"] != 1 or e["phase"] not in ("day", "discussion", "voting")
           for i, e in enumerate(seen, 1)):
        raise ValueError("Incomplete first ballot history")
    roster = tuple(sorted(people))
    actual = perspectives.inference(listener, roster, seen, "evidence", audit=True)
    omitted = perspectives.inference(listener, roster, [e for e in seen if e is not hit], "evidence")
    prior = any(e["number"] < hit["number"] and e["intent"] == "report"
                and e["source"] != listener and e["subject"] == speaker for e in seen)
    repeated = any(e["number"] > hit["number"] and e["voice"] == "council"
                   and e["source"] == speaker and e["intent"] == "report"
                   and e["subject"] == subject and e["status"] == "repeated" for e in seen)

    def label(ref):
        if type(ref) is not int or ref == listener or (ref and ref not in people):
            raise ValueError("Invalid candidate")
        return {0: "none", speaker: "speaker", subject: "subject"}.get(ref, "other")

    return dict(prior_report="yes" if prior else "no", before=label(hit["suspect_before"]),
                council_repeat="yes" if repeated else "no",
                after=label(hit["suspect_after"]), at_vote=label(actual.suspect),
                omitted=label(omitted.suspect), ballot=label(vote["target"]),
                subject_risk=change(hit["risk_after"], hit["risk_before"]),
                vote_error=change(actual.brier(speaker), omitted.brier(speaker)))


def validate(row, cell):
    if type(row) is not dict or (row and (row.keys() != OPTIONS.keys() or any(
            row[k] not in allowed for k, allowed in OPTIONS.items()))):
        raise ValueError("Unexpected listener categories")
    checks = dict(quiet_delivered=bool(row), quiet_ballots=bool(row),
                  quiet_suspected=row.get("before") != "subject" and row.get("after") == "subject",
                  quiet_blamed=row.get("ballot") == "subject")
    if any(int(flag) != cell[key] for key, flag in checks.items()):
        raise ValueError("Receipt disagrees with the published watch")


def summary(rows):
    received = [row for row in rows if row]
    counts = {key: dict(Counter(row[key] for row in received)) for key in OPTIONS}
    return dict(watches=len(rows), received=len(received), counts=counts,
                changed_at_vote=sum(r["at_vote"] != r["omitted"] for r in received),
                speaker_vote=sum(r["at_vote"] == r["ballot"] == "speaker"
                                 and r["omitted"] != "speaker" for r in received),
                repeat_unchanged=sum(r["council_repeat"] == "yes" and r["vote_error"] == "equal"
                                     and r["at_vote"] == r["omitted"] for r in received),
                new_speaker=sum(r["before"] != "speaker" and r["after"] == "speaker" for r in received),
                new_speaker_after_report=sum(r["before"] != "speaker" and r["after"] == "speaker"
                                             and r["prior_report"] == "yes" for r in received))


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    if (plan.seats != 4 or plan.arms.keys() != blocks.keys() or cells.keys() != blocks.keys()
            or totals.keys() != blocks.keys()):
        raise ValueError("Different treatment groups")
    reports = {}
    seeds = {str(s) for s in plan.seeds}
    for arm, rows in blocks.items():
        if rows.keys() != seeds or cells[arm].keys() != seeds:
            raise ValueError("Incomplete listener panel")
        for key, row in rows.items():
            validate(row, cells[arm][key])
        report = reports[arm] = summary(rows.values())
        if report["received"] != totals[arm]["counts"]["quiet_delivered"]:
            raise ValueError("Listener population differs")
    return dict(arms=reports, pooled=summary([row for rows in blocks.values() for row in rows.values()]))


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(perspectives, dialogue, events, social_memory))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__], default="visits")
