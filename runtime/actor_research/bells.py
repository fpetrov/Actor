"""Postgame reconciliation of separate Vigil council receipts and jobs.

A player can observe a council and still have no evidence for who rang.
Never infer the caller from proximity, a command attempt or a vote.
"""
from collections import Counter


METRICS = ("councils_seen", "missing_caller", "uncredited_caller", "convened", "call_attempts",
           "extra_call_attempts", "bell_backup_calls", "bell_assigned_calls", "bell_transitions")
ACTIVE = ("ringing", "discussion", "voting", "verdict")
CANCELLATIONS = ("cancelled", "generation_changed", "operation_cancelled")


def require(test):
    if not test:
        raise ValueError("Inconsistent owner receipts for the council")


def number(value, minimum=0):
    return type(value) is int and minimum <= value < 2**63


def receipts(player):
    result = {}
    prior = revision = 0
    for row in player["councils"]:
        day, at = row["day"], row["revision"]
        require(number(day, prior + 1) and number(at, revision + 1) and type(row["own"]) is bool)
        result[day] = at, row["own"]
        prior, revision = day, at
    return result


def check(action, views):
    day, start, end = action["day"], action["revision"], action["final_revision"]
    require(number(day, 1) and number(start, 1) and number(end, start)
            and action["phase"] == "day" and number(action["final_day"], day)
            and number(action["calls"]) and action["calls"] <= 1 and action["ok"] is False
            and action["status"] in ("cancelled", "expired", "failed", "blocked")
            and all(type(action[key]) is bool for key in ("caller", "transition", "assigned", "backup")))
    # A rejected command can return before the player sees the meeting.
    # When the receipt is already present it must agree with the observer.
    if day in views:
        require(start < views[day][0])
    same = action["final_day"] == day and action["final_phase"] in ACTIVE
    if action["caller"]:
        require(same and day in views and start < views[day][0] <= end and views[day][1])
    elif same and day in views and end >= views[day][0]:
        require(not views[day][1])
    if action["transition"]:
        require(action["caller"] and action["status"] == "cancelled" and action["calls"] == 1
                and action["reason"] in CANCELLATIONS)


def reconcile(players):
    """Return aggregate counts and per-owner action indices eligible to fulfil promises.

    Preserve the original metrics for pre-receipt studies. A missing owner or a
    missing job link is measurable. Neither can be repaired by voting on it.
    """
    if not any("councils" in p or "convene_transitions" in p
               or any("transition" in a for a in p["actions"]) for p in players):
        return Counter(), {}
    counts = Counter(dict.fromkeys(METRICS, 0), bell_games=1)
    days, owners, linked, approved = set(), set(), set(), {}
    attempts = Counter()
    for p in players:
        require("councils" in p and type(p["councils"]) is list and number(p.get("convene_transitions"))
                and number(p.get("assignment_day"), 1) and p["ref"] not in approved
                and not p["summary"]["effects"].get("convene"))
        views = receipts(p)
        days.update(views)
        for day, (_, own) in views.items():
            if own:
                require(day not in owners)
                owners.add(day)
        indices = approved[p["ref"]] = set()
        for i, a in enumerate(p["actions"]):
            if a["goal"] != "convene":
                require("transition" not in a)
                continue
            check(a, views)
            attempts[a["day"]] += a["calls"]
            if a["transition"]:
                require(a["day"] not in linked)
                linked.add(a["day"])
                indices.add(i)
                counts["bell_backup_calls"] += a["backup"]
                counts["bell_assigned_calls"] += a["assigned"]
        require(len(indices) == p["convene_transitions"])
        counts["bell_transitions"] += len(indices)
    counts.update(councils_seen=len(days), missing_caller=len(days - owners),
                  uncredited_caller=len(owners - linked), convened=len(owners),
                  call_attempts=sum(attempts.values()),
                  extra_call_attempts=sum(max(0, n - 1) for n in attempts.values()))
    return counts, approved
