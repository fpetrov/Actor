"""Verify witnessed abstentions after the watch. Never called by a playing agent."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict

from actor_vigil import claims, strategy, testimony

from . import perspectives, verdict


MODES = ("shadow", "guarded")
COUNTS = (
    "witness_attempts", "witness_unconfirmed", "witness_incomplete", "witness_eligible",
    "witness_supported", "witness_unseen", "witness_rare", "witness_ambiguous", "witness_conflicting",
    "witness_disagree", "witness_proposed_correct", "witness_proposed_wrong",
    "witness_applied", "witness_applied_correct", "witness_applied_wrong",
    "witness_gained", "witness_lost", "witness_missing",
)


def check_assignment(players, mode, expected):
    if mode is None:
        if expected is not None or any("witness" in p or any("supplement" in a for a in p.get("actions", ()))
                                       for p in players):
            raise ValueError("Unexpected testimony measurement")
        return
    if mode not in MODES or len(players) != 4:
        raise ValueError("Use four travellers and a registered testimony treatment")
    wire = None
    for p in players:
        data = p.get("witness")
        if (type(data) is not dict or data.keys() != {"mode", "profile"} or data["mode"] != mode
                or type(data["profile"]) is not str or len(data["profile"]) > strategy.MAX_BYTES
                or wire is not None and wire != data["profile"]):
            raise ValueError("Missing or inconsistent witness policy")
        wire = data["profile"]
    profile = strategy.decode(wire.encode())
    if profile.encode().decode() != wire or expected is not None and profile.sha256 != expected:
        raise ValueError("Mismatched witness profile")
    return profile.witness_selector().policies


def comparison(policies, player, roster, vote, marked):
    """Recompute from a single owner's ordered inputs up to the attempted command."""
    me = player["ref"]
    seen = [e for e in player["events"] if e["revision"] <= vote["revision"]]
    if any(e["number"] != i for i, e in enumerate(seen, 1)):
        if "supplement" in vote:
            raise ValueError("Cannot supplement an incomplete journal")
        return "incomplete", 0
    expected = None
    if marked:
        target = next((r["subject"] for r in reversed(seen[-48:]) if r["source"] == me
                       and r["intent"] in ("report", "accuse") and r["day"] == 1), 0)
    else:
        target = perspectives.inference(me, roster, seen, "evidence", audit=True).suspect
        if not target and not any(r["voice"] in claims.CERTAIN for r in seen):
            expected = testimony.suggest(policies, me, roster, seen)
    if expected is None:
        if "supplement" in vote or vote["target"] != target:
            raise ValueError("Changed an established, direct or marked ballot")
        return "locked", 0
    record = vote.get("supplement")
    if (type(record) is not dict or record != asdict(expected)
            or type(record["agreed"]) is not int or type(record["table"]) is not int):
        raise ValueError("Witness advice disagrees with the private receipts")
    applied = player["witness"]["mode"] == "guarded"
    if vote["target"] != (expected.agreed if applied else 0):
        raise ValueError("Unscheduled change to an abstention")
    return expected.status, expected.agreed


def counts(players, monster):
    """Assumes verdict.counts has checked the official tally against all four ballots."""
    mode = players[0].get("witness", {}).get("mode")
    if not mode or not all("verdict" in p for p in players):
        raise ValueError("Missing first-council evidence")
    policies = check_assignment(players, mode, None)
    roster = {p["ref"] for p in players}
    result = Counter(dict.fromkeys(COUNTS, 0))
    public = verdict.Record.model_validate(players[0]["verdict"]).ballot
    changed = public.tally if public else []
    for p in players:
        me = p["ref"]
        confirmed = False
        for a in p["actions"]:
            if a["goal"] != "vote" or a["day"] != 1:
                if "supplement" in a:
                    raise ValueError("Advice outside the first ballot")
                continue
            if (not public or a["phase"] != "voting" or type(a["target"]) is not int
                    or type(a["ok"]) is not bool or not roster <= set(public.seats)):
                raise ValueError("Invalid vote or incomplete first council")
            status, suggested = comparison(policies, p, roster, a, me == monster)
            if status == "incomplete":
                result["witness_incomplete"] += 1
            elif status != "locked":
                result["witness_attempts"] += 1
                if not a["ok"]:
                    result["witness_unconfirmed"] += 1
                else:
                    result["witness_eligible"] += 1
                    result["witness_" + status] += 1
                    if suggested:
                        outcome = "correct" if suggested == monster else "wrong"
                        result["witness_proposed_" + outcome] += 1
                        if mode == "guarded":
                            result["witness_applied"] += 1
                            result["witness_applied_" + outcome] += 1
                        # Reverse only confirmed interventions, holding other
                        # slips fixed. Do not draw a random winner from ties.
                        direction = 1 if mode == "shadow" else -1
                        changed[0] -= direction
                        changed[public.seats.index(suggested) + 1] += direction
            confirmed |= a["ok"]
        if me != monster and not confirmed:
            result["witness_missing"] += 1
    if public:
        if min(changed) < 0 or sum(changed) != len(public.seats):
            raise ValueError("Counterfactual slips do not conserve voters")
        at = public.seats.index(monster) + 1
        before = at in verdict.leaders(public.tally)
        after = at in verdict.leaders(changed)
        result["witness_gained"] = int(after and not before)
        result["witness_lost"] = int(before and not after)
    return dict(result)
