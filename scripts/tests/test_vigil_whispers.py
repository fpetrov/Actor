"""A fresh calculation with just one report removed from one listener's observations."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_whispers as study
from actor_research import perspectives
from actor_vigil import dialogue, social_memory

CFG = dict(memory="evidence", seats=4)


def game(*, repeat=False, prior=False, ballot=0, late=False, mode="whisper"):
    players = [dict(ref=i, summary=dict(role="werewolf" if i == 4 else "villager"),
                    speech=[], actions=[], events=[], evicted=0) for i in range(1, 5)]
    owner = players[-1]
    owner["speech"].append(dict(day=1, phase="day", topic="covert", status="succeeded", choice="report",
                                voice=mode, target=1, subject=2))
    book = perspectives.replay_ledger(1, (1, 2, 3, 4), [], "evidence")

    def heard(voice, source, target, subject, phase="day"):
        n = len(book.events) + 1
        book._record(social_memory.Receipt(n, 1, 0., voice, source, target, dialogue.Statement("report", subject)))
        book.events[-1].update(revision=n, phase=phase)

    if prior:
        heard("talk", 3, 0, 4)
    heard(mode, 4, 1, 2)
    if repeat:
        heard("council", 4, 0, 2, "discussion")
    vote = dict(goal="vote", ok=True, day=1, revision=len(book.events) + 1, target=ballot, phase="voting")
    if late:
        heard("talk", 3, 0, 4, "night")
        book.events[-1]["revision"] = vote["revision"] + 1
    players[0].update(actions=[vote], events=list(book.events))
    return players


def collect(**kw):
    people = game(**kw)
    original = deepcopy(people)
    row = study.collect(42, "stay", people, CFG)
    assert people == original
    return row


@pytest.mark.parametrize("mode", ["aside", "whisper"])
def test_once_only_at_the_earlier_horizon(mode):
    row = collect(mode=mode)
    assert row["subject_risk"] == "higher" and row["before"] == row["after"] == "none"
    # Both the alleged player and the speaker gain mass at a bystander's expense.
    # This improves the full Brier score even as the false allegation gains weight.
    assert row["vote_error"] == "lower" and row["council_repeat"] == "no"
    assert collect(mode=mode, late=True) == row
    again = collect(mode=mode, repeat=True)
    assert again["council_repeat"] == "yes" and again["vote_error"] == "equal"
    assert again["omitted"] == again["at_vote"] == "none"


def test_previous_evidence_can_make_the_reporter_the_suspect():
    row = collect(prior=True, ballot=4)
    assert row["prior_report"] == "yes"
    assert row["before"] == row["omitted"] == "none"
    assert row["after"] == row["at_vote"] == row["ballot"] == "speaker"
    assert row["vote_error"] == "lower"
    assert collect(prior=True, ballot=2) == dict(row, ballot="subject")
    totals = study.summary([{}, row, collect(repeat=True)])
    assert totals["changed_at_vote"] == totals["new_speaker_after_report"] == totals["speaker_vote"] == 1
    assert totals["repeat_unchanged"] == 1


@pytest.mark.parametrize("fault", ["missing", "duplicate", "eviction", "missing_vote", "extra_vote", "early_vote",
                                    "echo", "risk", "second", "subject", "role", "gap", "night", "listener"])
def test_only_one_matching_receipt_in_a_complete_private_history(fault):
    people = game()
    p, offer = people[0], people[-1]["speech"][0]
    vote, hit = p["actions"][0], p["events"][0]
    if fault == "missing":
        p["events"].clear()
    if fault == "duplicate":
        p["events"].append(dict(hit))
    if fault == "eviction":
        p["evicted"] = 1
    if fault == "missing_vote":
        vote["ok"] = False
    if fault == "extra_vote":
        p["actions"].append(dict(vote))
    if fault == "early_vote":
        vote["revision"] = hit["revision"]
    if fault == "echo":
        hit["echo"] = True
    if fault == "risk":
        hit["risk_after"] = 0
    if fault == "second":
        people[-1]["speech"].append(dict(offer))
    if fault == "subject":
        offer["subject"] = 4
    if fault == "role":
        p["summary"]["role"] = "vampire"
    if fault == "gap":
        hit["number"] = 2
    if fault == "night":
        offer["phase"] = "night"
    if fault == "listener":
        vote["target"] = 1
    with pytest.raises(ValueError):
        study.collect(42, "stay", people, CFG)


def example():
    plan = SimpleNamespace(seats=4, arms={"stay": {}}, seeds=[1, 2])
    blocks = {"stay": {"1": collect(), "2": {}}}
    cells = {"stay": {str(k): dict(quiet_delivered=v, quiet_ballots=v, quiet_suspected=0, quiet_blamed=0)
                      for k, v in [(1, 1), (2, 0)]}}
    totals = {"stay": {"counts": {"quiet_delivered": 1}}}
    return plan, blocks, cells, totals


def test_silent_starts_are_retained_but_excluded_from_the_listener_count():
    for status in ("timed_out", "withheld"):
        people = game()
        people[0]["events"].clear()
        people[-1]["speech"][0]["status"] = status
        assert study.collect(42, "stay", people, CFG) == {}
    report = study.calculate("visits", *example())
    assert report["pooled"]["watches"] == 2 and report["pooled"]["received"] == 1


@pytest.mark.parametrize("fault", ["excess", "category", "shape", "missing", "panel", "arm", "count", "case"])
def test_public_replay_is_tied_to_original_starts_and_does_not_admit_private_fields(fault):
    plan, blocks, cells, totals = example()
    row = blocks["stay"]["1"]
    if fault == "excess":
        row["speaker_ref"] = 4
    if fault == "category":
        row["before"] = "name"
    if fault == "shape":
        blocks["stay"]["2"] = []
    if fault == "missing":
        blocks["stay"].pop("2")
    if fault == "arm":
        plan.arms["extra"] = {}
    if fault == "count":
        totals["stay"]["counts"]["quiet_delivered"] = 2
    if fault == "case":
        cells["stay"]["1"]["quiet_blamed"] = 1
    with pytest.raises(ValueError):
        study.calculate("routes" if fault == "panel" else "visits", plan, blocks, cells, totals)
