"""Reconcile self-care observations independently of completed treatment jobs."""
from collections import Counter

METRICS = ("self_attempts", "self_stopped", "self_cleared", "self_spent_one", "self_observed",
           "self_villager", "self_werewolf", "self_vampire")


def receipt(decision):
    """Keep the two private snapshots small and omit names, targets, positions and text."""
    def sample(frame):
        x = frame.facts
        return {key: x[key] for key in ("day", "phase", "revision", "wounded", "bleeding", "out")} | dict(
            bandages=x["item.bandage"], sequence=frame.sequence, status=frame.status)
    if (decision.choice != "recover" or decision.result.recipe != "recover"
            or decision.before.boundary[:2] != decision.after.boundary[:2]):
        raise ValueError("Unexpected recovery owner or goal")
    return dict(before=sample(decision.before), after=sample(decision.after), calls=decision.result.calls,
                confirmed=decision.result.confirmed, result=decision.result.status, seen=decision.observed_transition)


def require(ok):
    if not ok:
        raise ValueError("Inconsistent self-care observations")


def generation(s):
    return f"{s['day']}:{s['phase']}:{int(s['out'])}:{int(s['wounded'])}"


def examine(action, counts):
    doc = action.get("self_care")
    require(type(doc) is dict and set(doc) == {"before", "after", "calls", "confirmed", "result", "seen"})
    start, end = doc["before"], doc["after"]
    for s in (start, end):
        require(type(s) is dict and set(s) == {"day", "phase", "revision", "wounded", "bleeding", "out",
                                               "bandages", "sequence", "status"}
                and all(type(s[k]) is bool for k in ("wounded", "bleeding", "out"))
                and all(type(s[k]) is int and s[k] > 0 for k in ("day", "revision", "sequence"))
                and type(s["bandages"]) is int and s["bandages"] >= 0 and type(s["phase"]) is str
                and s["status"] in ("playing", "terminated", "truncated"))
    require(type(doc["seen"]) is bool and type(doc["calls"]) is type(doc["confirmed"]) is int
            and 0 <= doc["confirmed"] <= doc["calls"] <= 1
            and doc["result"] in ("succeeded", "cancelled", "expired", "blocked", "failed")
            and action["ok"] is (doc["result"] == "succeeded" and doc["confirmed"] == 1)
            and action["generation"] == generation(start)
            and all(action[k] == start[k] and type(action[k]) is type(start[k]) for k in ("revision", "day", "phase"))
            and start["status"] == "playing" and start["phase"] in ("day", "night")
            and not start["out"] and start["bleeding"] and start["wounded"] and start["bandages"] > 0
            and end["sequence"] >= start["sequence"] and end["revision"] >= start["revision"])
    comparable = (end["status"] == "playing" and end["phase"] == start["phase"] and end["day"] == start["day"]
                and end["revision"] > start["revision"] and end["sequence"] > start["sequence"] and not end["out"])
    cleared = comparable and not end["wounded"] and not end["bleeding"]
    spent = comparable and start["bandages"] - end["bandages"] == 1
    stopped = doc["result"] == "cancelled"
    seen = (cleared and spent and stopped and doc["calls"] == 1 and not doc["confirmed"]
            and action["reason"] in ("cancelled", "generation_changed", "operation_cancelled"))
    require(doc["seen"] is seen)
    counts.update(self_attempts=1, self_stopped=int(stopped), self_cleared=int(cleared), self_spent_one=int(spent),
                  self_observed=int(seen))
    return seen


def reconcile(players):
    """Do not reconstruct a missing receipt from survival or the next job."""
    if not any("self_transitions" in p or any("self_care" in a for a in p["actions"]) for p in players):
        return Counter()
    counts = Counter(dict.fromkeys(METRICS, 0), self_games=1)
    for p in players:
        require(type(p.get("self_transitions")) is int and type(p.get("summary")) is dict)
        role = p["summary"].get("role")
        require(role in ("villager", "werewolf", "vampire"))
        seen = last_healthy = 0
        for action in p["actions"]:
            if action["goal"] == "recover":
                observed = examine(action, counts)
                # A later injury needs a fresh observation, including when
                # two treatments of the same player occur in one night.
                require(action["revision"] > last_healthy)
                if observed:
                    last_healthy = action["self_care"]["after"]["revision"]
                    seen += 1
            else:
                require("self_care" not in action)
        require(p["self_transitions"] == seen)
        counts["self_" + role] += seen
    return counts
