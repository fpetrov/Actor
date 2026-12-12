"""An owner's first day of cover for a bell volunteer. Offline counts only."""
from __future__ import annotations

from collections import Counter

from actor_vigil.play import distance

from . import bells

METRICS = (
    "delegates", "sponsors", "marked_volunteers", "free_hand", "holding_kit", "spare_kits",
    "ring_seen", "near_at_ring", "sponsor_near", "night_seen", "night_supplied", "night_ready",
    "backup_selected", "standby_arrived", "early_aid", "after_council_aid",
)
START = .82
EARLY = START + 20 / 180


class Observer:
    """No position, target name, chat text, foreign evidence or later frames."""
    def __init__(self):
        self.rows = {}

    def __call__(self, frame, view):
        x = frame.facts
        if x["day"] != 1 or x["out"] or x["role"] != "villager":
            return
        key = None
        if x.get("delegated") and x["clock"] >= .56:
            key = "delegate"
        elif view.phase == "ringing" and view.at_council:
            key = "ring"
        elif view.phase == "night":
            key = "night"
        if key is None or key in self.rows:
            return
        hand = "kit" if x["active"] == "Bandage" else "other" if x["active"] else "empty"
        row = dict(revision=x["revision"], clock=x["clock"], stock=x["item.bandage"], hand=hand)
        if key == "delegate":
            row.update(volunteer=x["delegated"], sponsor=x["sponsor"])
        if key == "ring":
            row.update(near=view.work.HasField("belfry") and distance(view.watch.position, view.work.belfry) <= 64)
        self.rows[key] = row


def require(test):
    if not test:
        raise ValueError("Inconsistent first-day bell observations")


def instant(x):
    return type(x) in (int, float) and 0 <= x <= 1


def exchange(p, row):
    """Both receipts must predate the decision and identify the same invitation."""
    sponsor, volunteer = row["sponsor"], row["volunteer"]
    require(bells.number(sponsor, 1) and bells.number(volunteer, 1)
            and volunteer not in (p["ref"], sponsor))
    invite = False
    for e in p["events"]:
        if e["day"] != 1 or e["revision"] > row["revision"]:
            continue
        if e["intent"] == "invite_bell" and (e["source"], e["target"]) == (sponsor, volunteer):
            invite = True
        if invite and e["intent"] == "accept_bell" and (e["source"], e["target"]) == (volunteer, sponsor):
            return
    raise ValueError("Missing owner-local bell agreement")


def counts(players, monster):
    out = Counter(dict.fromkeys(METRICS, 0))
    for p in players:
        rows = p.get("bell_window")
        require(type(rows) is dict and rows.keys() <= {"delegate", "ring", "night"}
                and (not rows or p["ref"] != monster))
        council = bells.receipts(p).get(1)
        previous = 0
        sponsor = False
        for key in ("delegate", "ring", "night"):
            if key not in rows:
                continue
            row = rows[key]
            rev, clock = row["revision"], row["clock"]
            require(bells.number(rev, previous + 1) and instant(clock) and bells.number(row["stock"])
                    and row["hand"] in ("kit", "empty", "other") and (row["hand"] != "kit" or row["stock"]))
            previous = rev
            if key == "delegate":
                require(.56 <= clock <= .64 and (not council or rev < council[0]))
                exchange(p, row)
                sponsor = row["sponsor"] == p["ref"]
                out.update(delegates=1, sponsors=sponsor, marked_volunteers=row["volunteer"] == monster,
                           free_hand=row["hand"] == "empty", holding_kit=row["hand"] == "kit",
                           spare_kits=row["stock"] >= 2)
            elif key == "ring":
                require(council and rev == council[0] and type(row["near"]) is bool)
                out.update(ring_seen=1, near_at_ring=row["near"], sponsor_near=sponsor and row["near"])
            else:
                require(not council or rev > council[0])
                out.update(night_seen=1, night_supplied=row["stock"] > 0, night_ready=row["hand"] == "kit")

        for a in p["actions"]:
            if a["goal"] in ("standby", "ready_backup"):
                require(p["ref"] != monster and a["phase"] == "day")
                if a["day"] == 1:
                    start = rows.get("delegate")
                    require(start and start["revision"] <= a["revision"])
                    if a["ok"]:
                        out["standby_arrived" if a["goal"] == "standby" else "backup_selected"] += 1
            if a["goal"] != "rescue":
                continue
            require(instant(a["end_clock"]) and bells.number(a["end_day"], a["day"]))
            if (p["ref"] != monster and council and a["ok"] and a["phase"] == a["end_phase"] == "night"
                    and a["day"] == a["end_day"] == 1 and a["revision"] > council[0]):
                out["after_council_aid"] += 1
                # The same night continues through midnight. A completion there is late.
                out["early_aid"] += START <= a["end_clock"] <= EARLY
    return out
