"""Predict another voter's choice with the information available before voting.

Predictions are functions of one observer's receipts only. Pair selection,
private evidence checks and vote scoring happen after the predictions.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from actor_vigil.events import IDENTIFIED, VOICES
from . import perspectives, stats

MODELS = ("prior", "self_projection", "before", "public", "all_words", "shared")
STAGES = ("neither", "observer_only", "listener_only", "both")
SUBSETS = ("all", *STAGES, "mistaken", "wrong_ballot", "changed")
KEYS = ("number", "revision", "day", "voice", "source", "target", "intent", "subject")


def early(event):
    return event["day"] == 1 and event["phase"] in ("day", "ringing", "discussion")


def predict(observer, roster, events, memory):
    """One complete set of predictions, even for nonvoters and the unknown marked seat."""
    rows = [{k: e[k] for k in KEYS} for e in events if early(e)]
    public = [e for e in rows if e["voice"] == "council"]
    street = [e for e in events if early(e) and e["phase"] != "discussion" and e["voice"] in VOICES]
    answers = {}
    for peer in roster:
        if peer == observer:
            continue
        shared = [{k: e[k] for k in KEYS} for e in street if peer in (e["source"], e["target"])]
        answers[peer] = {
            **perspectives.shadow(observer, peer, roster, rows, memory),
            "before": perspectives.inference(peer, roster, shared, memory),
            "public": perspectives.inference(peer, roster, public, memory),
        }
    return answers


def count_pair(predictions, actual, ballot, culprit, *, own_sight, peer_sight):
    """Use the target's private state for scoring only, never to choose a prediction."""
    groups = ["all", STAGES[int(own_sight) + 2 * int(peer_sight)]]
    if actual.suspect not in (0, culprit):
        groups.append("mistaken")
    if ballot not in (0, culprit):
        groups.append("wrong_ballot")
    if predictions["public"].suspect != predictions["shared"].suspect:
        groups.append("changed")
    row = Counter(pairs=1)
    if not ballot:
        row["abstained"] = 1
    for method in MODELS:
        guess = predictions[method]
        if guess.suspect == ballot:
            row[method + ("_named" if ballot else "_abstained")] += 1
        elif guess.suspect:
            row[method + "_incorrect_name"] += 1
        row[method + "_distance"] += guess.difference(actual)
    return groups, row


def evaluate(players, memory):
    roster = tuple(sorted(p["ref"] for p in players))
    if len(roster) != len(set(roster)) or len(roster) < 3:
        raise ValueError("Invalid audience")
    forecasts = {p["ref"]: predict(p["ref"], roster, p["events"], memory) for p in players}
    culprit, = [p["ref"] for p in players if p["summary"]["role"] != "villager"]
    votes, sights = {}, {}
    for p in players:
        owner, events = p["ref"], p["events"]
        perspectives.verify_replay(p, roster, memory)
        if p["evicted"]:
            raise ValueError("Incomplete opportunity to reconstruct the first discussion")
        if owner == culprit:
            continue
        actions = [a for a in p["actions"] if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
        if not actions:
            continue
        vote, = actions
        # Revision is compared only within this guest. The observer never
        # uses another guest's clock or ballot as an input to the forecast.
        if (vote["phase"] != "voting" or vote["target"] == owner or vote["target"] not in (0, *roster)
                or any(early(e) and e["revision"] > vote["revision"] for e in events)):
            raise ValueError("Invalid pre-vote timeline")
        receipts = [e for e in events if e["revision"] <= vote["revision"]]
        sights[owner] = any(early(e) and e["voice"] in IDENTIFIED for e in receipts)
        votes[owner] = perspectives.inference(owner, roster, receipts, memory), vote["target"]
    counts = defaultdict(Counter)
    counts["all"]["pairs"] = 0
    for observer in votes:
        for peer, (actual, ballot) in votes.items():
            if peer == observer:
                continue
            groups, row = count_pair(forecasts[observer][peer], actual, ballot, culprit,
                                     own_sight=sights[observer], peer_sight=sights[peer])
            for name in groups:
                counts[name].update(row)
    return stats.rounded(counts)
