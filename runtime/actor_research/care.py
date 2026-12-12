"""Post-match aid routing. Authority revisions order independent guest observations."""
from __future__ import annotations

from collections import Counter
import math


COUNTS = ("patient_visits", "overlap_visits", "direct_interventions", "successful_rescues",
          "resident_rescues", "player_rescues", "redirected", "redirected_ok",
          "reclaimed", "kits_shown", "offers_spoken", "backup_wait_s", "helper_visible_s",
          "helper_heard_s", "cancel_approach", "next_same_success", "next_other_success",
          "next_attempt", "next_shelter", "next_other", "next_missing", "unsuccessful_aid")
WINDOW = 24


def counts(players, *, strict=True):
    """A common handle in two approaches is a possible overlap, not proof of waste.

    Earlier watches lack a per-owner incident key. The immediate-success
    category for those watches checks matching person only. Never join
    incidents between participants, since numbers are observer-local.
    """
    result = Counter(dict.fromkeys(COUNTS, 0))
    refs = {p["ref"] for p in players}
    attempts = []
    for p in players:
        if p["summary"]["role"] != "villager":
            continue
        rows = p["actions"]
        if strict:
            for key in ("helper_visible_s", "helper_heard_s"):
                value = p["profile"].get(key, 0.)
                if not math.isfinite(value) or not 0 <= value <= p["summary"]["seconds"] + .1:
                    raise ValueError("Inconsistent helper visibility")
                result[key] += value
            result["backup_wait_s"] += p["summary"]["waits"].get("backup", 0.)
        result["offers_spoken"] += sum(s["choice"] == "attend" and s["status"] == "succeeded" for s in p["speech"])
        for j, a in enumerate(rows):
            name, patient = a["goal"], a["patient"]
            if name == "ready_kit" and a["ok"]:
                result["kits_shown"] += 1
            if name not in ("approach", "rescue"):
                continue
            if (not patient or patient == p["ref"] or not 0 < a["revision"]
                    or strict and not a["incident"].startswith(f"patient.{patient}.")):
                raise ValueError("A recovery decision must refer to a visible patient")
            attempts.append((p["ref"], a))
            if a.get("redirected"):
                result["redirected"] += 1
                result["redirected_ok"] += a["ok"]
            result["reclaimed"] += bool(a.get("reclaimed"))
            if name == "rescue":
                result["direct_interventions"] += 1
                result["unsuccessful_aid"] += not a["ok"]
                if a["ok"]:
                    result["successful_rescues"] += 1
                    result["player_rescues" if patient in refs else "resident_rescues"] += 1
            else:
                result["patient_visits"] += 1
                if a["reason"] != "cancelled":
                    continue
                result["cancel_approach"] += 1
                after = rows[j+1] if j+1 < len(rows) else None
                if not after or (a["day"], a["phase"]) != (after["day"], after["phase"]):
                    next_action = "missing"
                elif after["goal"] == "rescue":
                    same = patient == after["patient"] and (not strict or a["incident"] == after["incident"])
                    next_action = ("same_success" if same else "other_success") if after["ok"] else "attempt"
                else:
                    next_action = "shelter" if after["goal"] == "shelter" else "other"
                result["next_" + next_action] += 1
    for ref, approach in attempts:
        if approach["goal"] == "approach":
            result["overlap_visits"] += any(
                other != ref and approach["day"] == row["day"] and approach["phase"] == row["phase"]
                and approach["patient"] == row["patient"] and abs(approach["revision"] - row["revision"]) <= WINDOW
                for other, row in attempts)
    return dict(result)

DELAYS = ("aid_unconfirmed_s", "aid_confirmed_s", "aid_timeouts", "aid_unseen", "aid_recovered",
          "aid_unconfirmed_spend", "approach_changed", "approach_changed_s", "approach_s")


def delay_counts(players):
    """Sum job elapsed time across seats, including rooms with no treatment attempted.

    The patient can change because another person appears closer or the
    phase advances. A cancellation is not itself evidence of a stale task.
    """
    out = Counter(dict.fromkeys(DELAYS, 0))
    for p in players:
        if p.get("aid_window") is not True:
            raise ValueError("Partial aid timing")
        if p["summary"]["role"] != "villager":
            continue
        for row in p["actions"]:
            if row["goal"] not in ("approach", "rescue"):
                continue
            t, spent = row["seconds"], row.get("kit_delta")
            if (type(t) not in (int, float) or not math.isfinite(t) or not 0 <= t <= 180
                    or type(row.get("same_wound")) is not bool or type(spent) is not int
                    or spent not in (0, 1) or type(row["ok"]) is not bool
                    or row["ok"] != (row["reason"] == "completed")):
                raise ValueError("Invalid aid receipt")
            if row["goal"] == "approach":
                if spent:
                    raise ValueError("Navigation should not consume supplies")
                out["approach_s"] += t
                if not row["same_wound"]:
                    out["approach_changed"] += 1
                    out["approach_changed_s"] += t
            elif row["ok"]:
                if spent != 1:
                    raise ValueError("A confirmed treatment requires a bandage")
                out["aid_confirmed_s"] += t
            else:
                out["aid_unconfirmed_s"] += t
                out["aid_timeouts"] += row["reason"] == "observation_timeout"
                out["aid_unseen"] += row["reason"] == "patient_missing"
                out["aid_recovered"] += row["reason"] == "patient_recovered"
                out["aid_unconfirmed_spend"] += spent
    return dict(out)
