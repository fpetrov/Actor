"""Post-match checks for fixed-duration responses to a public warning."""
from __future__ import annotations

from collections import Counter
import math

from actor_vigil.warnings import DELAYS, DURATION

METRICS = ("alert_heard", "alert_exposed", "alert_wait_s", "night_approaches", "night_cancelled",
           "night_turns", "turn_s", "turned_back", "night_confirmations", "night_refuges")


def replay(player, roster, delay):
    """Compare first-call timers with this owner's receipt numbers, never another's."""
    rows = player["warning"]
    if type(rows) is not list or player["evicted"]:
        raise ValueError("Missing or incomplete warning record")
    expected = {}
    if player["summary"]["role"] == "villager":
        for e in player["events"]:
            if (e["source"] in roster and e["source"] != player["ref"] and e["voice"] == "call"
                    and e["intent"] == "danger" and e["phase"] == "night"):
                expected.setdefault(e["day"], (e["number"], e["revision"]))
    if len(rows) != len(expected):
        raise ValueError("Wrong number of warnings")
    held = 0
    for r, (day, pair) in zip(rows, expected.items(), strict=True):
        if (set(r) != {"day", "number", "revision", "first_ms", "last_ms"}
                or any(type(r[k]) is not int or r[k] <= 0 for k in ("day", "number", "revision"))
                or r["day"] != day or (r["number"], r["revision"]) != pair):
            raise ValueError("Incorrect first warning receipt")
        first, last = r["first_ms"], r["last_ms"]
        if first is not None or last is not None:
            if (delay is None or type(first) is not int or type(last) is not int
                    or not 1000*delay <= first <= last < 1000*(delay+DURATION)):
                raise ValueError("Walk deferred outside the assigned interval")
            held += 1
    seconds = player["summary"]["waits"].get("warning", 0.)
    if (type(seconds) not in (float, int) or not math.isfinite(seconds)
            or not 0 <= seconds <= player["summary"]["seconds"] + .1 or seconds and not held):
        raise ValueError("Inconsistent waiting time")
    return dict(alert_heard=int(bool(rows)), alert_exposed=int(bool(held)), alert_wait_s=seconds)


def counts(players):
    result = Counter(dict.fromkeys(METRICS, 0))
    modes = {p["care"] for p in players}
    roster = {p["ref"] for p in players}
    if (len(modes) != 1 or not modes <= DELAYS.keys() or len(roster) != len(players)
            or not all("warning" in p for p in players)):
        raise ValueError("Mix of warning treatments or incomplete coverage")
    delay = DELAYS[modes.pop()]
    for p in players:
        report = replay(p, roster, delay)
        result.update(report)
        exposed = {r["day"]: r["revision"] for r in p["warning"] if r["first_ms"] is not None}
        actions = p["actions"]
        previous = 0
        for i, a in enumerate(actions):
            if (type(a["revision"]) is not int or a["revision"] < previous
                    or type(a["warning_hold"]) is not bool or type(a["ok"]) is not bool):
                raise ValueError("Inconsistent alert decision trace")
            previous = a["revision"]
            if a["warning_hold"] and (a["phase"] != "night" or a["goal"] in ("approach", "rescue")
                                      or type(a["day"]) is not int or a["day"] not in exposed
                                      or a["revision"] < exposed[a["day"]]):
                raise ValueError("Inconsistent action during warning")
            if p["summary"]["role"] != "villager" or a["phase"] != "night":
                continue
            if a["goal"] == "rescue" and a["ok"]:
                result["night_confirmations"] += 1
            if a["goal"] != "approach":
                continue
            result["night_approaches"] += 1
            if a["reason"] != "cancelled":
                continue
            result["night_cancelled"] += 1
            if a["ok"] or type(a["seconds"]) not in (int, float) or not 0 <= a["seconds"] <= 900:
                raise ValueError("Invalid walk cancellation")
            if i+1 == len(actions):
                continue
            nxt = actions[i+1]
            if nxt["goal"] != "shelter" or nxt["phase"] != "night" or nxt["day"] != a["day"]:
                continue
            result["night_turns"] += 1
            result["turn_s"] += a["seconds"]
            result["night_refuges"] += nxt["ok"]
            # The next care decision may originate from a new sighting.
            # Use recipient identity, without claiming the wound persisted.
            care = next((r for r in actions[i+2:] if r["goal"] in ("approach", "rescue")), None)
            if (care and care["goal"] == "approach" and care["day"] == a["day"]
                    and care["phase"] == "night" and care["patient"] == a["patient"]):
                result["turned_back"] += 1
    return dict(result)
