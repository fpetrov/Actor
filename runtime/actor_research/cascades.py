"""Measure support for a vote from ordered personal receipts after a match."""
from __future__ import annotations

from collections import Counter, defaultdict

from actor_vigil.dialogue import IDENTIFICATIONS
from actor_vigil.events import IDENTIFIED, SIGHTS
from . import perspectives


def opening(seen, day, roster):
    """First explicit council report known to this observer, including own echo."""
    return next((e for e in seen if e["day"] == day and e["voice"] == "council"
                 and e["intent"] in IDENTIFICATIONS and e["subject"] in roster
                 and e["source"] in roster), None)


def diagnose(counts, owner, vote, seen, report, roster, culprit, memory):
    """Additional contrasts use the *same* actions and recipients in all replays."""
    target = vote["target"]
    if type(target) is not int or target and (target not in roster or target == owner):
        raise ValueError("Unexpected voter or ballot target")
    counts["votes"] += 1
    counts["correct"] += target == culprit
    counts["abstained"] += not target
    wrong = bool(target and target != culprit)
    counts["wrong"] += wrong
    identified = any(e["voice"] in IDENTIFIED for e in seen)
    counts["identified"] += identified
    if report:
        author, subject = report["source"], report["subject"]
        # Count at most one match per ballot, even if several people repeat
        # one target. A first-hand corroboration is not an endorsement.
        repeats = {e["source"] for e in seen
                   if e["number"] > report["number"] and e["day"] == report["day"]
                   and e["voice"] == "council" and e["subject"] == subject
                   and e["intent"] in ("accuse", "relay") and e["source"] in roster - {author, culprit}}
        others = repeats - {owner}
        counts["report"] += 1
        counts["report_echo"] += owner == author
        counts["opening_marked"] += author == culprit
        counts["opening_matches"] += subject == target
        counts["repeated_self"] += owner in repeats
        counts["repeated_other"] += bool(others)
        counts["repeated_wrong"] += bool(others and wrong and target == subject)
        if author == culprit:
            counts["repeated_marked"] += bool(others)
            counts["joined_marked"] += subject == target
            counts["joined_after_repeat"] += bool(others and subject == target)
            counts["framed_voter"] += subject == owner
        elif subject == culprit:
            counts["truth_matches"] += subject == target

    computed = perspectives.inference(owner, roster, seen, memory).suspect
    if not target or target != computed:
        return
    counts["supported"] += 1
    counts["supported_wrong"] += wrong
    # Hidden identity is a diagnostic label. No participant can execute these
    # deletions during play. Never remove firsthand observations *of* a speaker.
    def retained(marked, endorsements):
        return [e for e in seen if e["echo"] or e["voice"] in SIGHTS or not (
            (marked and e["source"] == culprit)
            or (endorsements and e["intent"] in ("accuse", "relay")))]
    for name, subset in (("marked", retained(True, False)),
                         ("endorsements", retained(False, True)),
                         ("both", retained(True, True)),
                         ("players", [e for e in seen if e["echo"] or e["voice"] in SIGHTS
                                      or e["source"] not in roster])):
        lost = perspectives.inference(owner, roster, subset, memory).suspect != target
        counts["lost_" + name] += lost
        counts["lost_wrong_" + name] += lost and wrong


def evaluate(people, memory):
    """One block, no text, identities or observer-level rows in output."""
    grade = perspectives.evaluate(people, memory)
    if grade["incomplete_ledgers"]:
        return Counter(games=1, incomplete=1)
    roster = {p["ref"] for p in people}
    culprit = next(p["ref"] for p in people if p["summary"]["role"] != "villager")
    counts = Counter(games=1, complete=1)
    days = defaultdict(set)
    for player in people:
        owner = player["ref"]
        if owner == culprit:
            continue
        for vote in player["actions"]:
            if vote["goal"] != "vote" or not vote["ok"]:
                continue
            seen = [e for e in player["events"] if e["revision"] <= vote["revision"]]
            first = opening(seen, vote["day"], roster)
            days[vote["day"]].add((first["source"], first["intent"], first["subject"]) if first else None)
            diagnose(counts, owner, vote, seen, first, roster, culprit, memory)
    for kinds in days.values():
        counts["councils"] += 1
        if len(kinds) > 1:
            counts["different_openings"] += 1
        elif None in kinds:
            counts["no_report"] += 1
        else:
            author, _, target = next(iter(kinds))
            counts["first_marked"] += author == culprit
            counts["first_true"] += target == culprit
            counts["first_other_wrong"] += target != culprit and author != culprit
    # Cross-check the separately implemented primary removal contrasts.
    for key, other in (("votes", "ballots"), ("supported", "endorsed"),
                       ("lost_players", "sensitive_player_words"), ("lost_marked", "sensitive_marked_words"),
                       ("lost_wrong_marked", "misled_marked_words"), ("lost_wrong_players", "misled_player_words")):
        if counts[key] != grade[other]:
            raise ValueError("Conflicting support diagnostics")
    return counts
