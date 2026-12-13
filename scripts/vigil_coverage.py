"""Distinguish aid jobs, observed injuries and distinct intended patients within a watch."""
from __future__ import annotations

from collections import Counter
import math
import sys

from actor_research import care, stats
from actor_vigil import play
import vigil_analysis

PANELS = ("care", "response")
CHECKS = ("patient_visits", "direct_interventions", "successful_rescues", "player_rescues", "resident_rescues")
SECONDS = ("civilian_seconds", "wounded_seconds", "visible_seconds")
FIELDS = (*CHECKS, *SECONDS, "villagers", "seen", "healthy_again", "started", "attempted", "confirmed",
          "patients_targeted", "several_helpers", "players_treated", "residents_treated",
          "anonymous_approaches", "anonymous_started")
EPS = .00001
UNIDENTIFIED = ("anonymous_interventions", "anonymous_successes", "anonymous_attempted", "anonymous_confirmed")


def design(panel):
    if panel not in PANELS:
        raise ValueError("Unknown patient coverage protocol")
    revision = "v3" if panel == "response" else "v2"
    return dict(study=f"vigil.coverage.{revision}", panel=panel)


def counts(player, treated, *, timed=False):
    """An observer may return to the same injury after losing sight of that person."""
    profile = player["profile"]
    seen = profile.get("injuries_seen", 0)
    closed = profile.get("recoveries_seen", 0)
    budget = player["summary"]["seconds"]
    hurt = profile.get("wounded", 0.)
    visible = profile.get("patient_visible", 0.)
    if (type(seen) is not int or type(closed) is not int or not 0 <= closed <= seen
            or not all(type(s) in (int, float) and 0 <= s <= 3600 for s in (budget, hurt, visible))
            or max(hurt, visible) > budget + .1):
        raise ValueError("Inconsistent personal injury observations")
    started, attempted, confirmed = set(), set(), set()
    anonymous, approaches = set(), 0
    interventions = successes = 0
    for job in player["actions"]:
        if job["goal"] not in ("approach", "rescue"):
            continue
        patient = job["patient"]
        key = job["incident"]
        if (type(patient) is not int or patient <= 0 or patient == player["ref"]
                or patient == play.BEAST and job["goal"] != "approach" and not timed
                or not isinstance(key, str) or not key.startswith(f"patient.{patient}.")):
            raise ValueError("Expected a visible patient in this observer's history")
        n = key.removeprefix(f"patient.{patient}.")
        if (not n.isascii() or not n.isdecimal() or n.startswith("0") or len(n) > 9
                or int(n) > seen or type(job["ok"]) is not bool):
            raise ValueError("Invalid observer episode")
        started.add(key)
        if patient == play.BEAST:
            # A historical assignment records an appearance, never an identity.
            anonymous.add(key)
            approaches += job["goal"] == "approach"
        if job["goal"] == "rescue":
            attempted.add(key)
            if job["ok"]:
                confirmed.add(key)
                if patient != play.BEAST:
                    treated.add(patient)
            if patient == play.BEAST:
                interventions += 1
                successes += job["ok"]
    if len(started) > seen:
        raise ValueError("Too many observer episodes")
    extra = dict(anonymous_interventions=interventions, anonymous_successes=successes,
                 anonymous_attempted=len(anonymous & attempted), anonymous_confirmed=len(anonymous & confirmed))
    return dict(villagers=1, seen=seen, healthy_again=closed, civilian_seconds=budget, wounded_seconds=hurt,
                visible_seconds=visible, started=len(started), attempted=len(attempted), confirmed=len(confirmed),
                anonymous_started=len(anonymous), anonymous_approaches=approaches, **(extra if timed else {}))


def collect(_seed, _arm, people, _settings):
    roster = {p["ref"] for p in people}
    if len(roster) != len(people) or any(type(r) is not int or r <= 0 or r == play.BEAST for r in roster):
        raise ValueError("Invalid controlled roster")
    treated, visitors = set(), Counter()
    timed = _settings.get("aid_window") is True
    out = Counter(dict.fromkeys(FIELDS + (UNIDENTIFIED if timed else ()), 0))
    for player in people:
        if player["summary"]["role"] == "villager":
            out.update(counts(player, treated, timed=timed))
            visitors.update({j["patient"] for j in player["actions"] if j["goal"] in ("approach", "rescue")
                             and j["patient"] != play.BEAST})
    # Join public human handles after the watch. No observer's episode ID
    # or private line is ever shared with another guest or written to blocks.
    out.update(players_treated=len(treated & roster), residents_treated=len(treated - roster),
               patients_targeted=len(visitors), several_helpers=sum(n > 1 for n in visitors.values()))
    receipt = care.counts(people)
    out.update({k: receipt[k] for k in CHECKS})
    return stats.rounded(dict(out))


def validate(row, cell, seats, *, timed=False):
    if (row.keys() != set(FIELDS + (UNIDENTIFIED if timed else ()))
            or any(type(n) not in (int, float) or not 0 <= n <= 10**7 or not math.isfinite(n)
                   or k not in SECONDS and type(n) is not int for k, n in row.items())
            or any(row[k] != cell[k] for k in CHECKS) or row["villagers"] != seats - 1
            or not 0 < row["civilian_seconds"] <= 3600 * (seats - 1)
            or max(row["wounded_seconds"], row["visible_seconds"]) > row["civilian_seconds"] + .1 * seats
            or row["healthy_again"] > row["seen"]):
        raise ValueError("Inconsistent coverage counts or room scores")
    distinct = row["players_treated"] + row["residents_treated"]
    named = row["started"] - row["anonymous_started"]
    trips = row["patient_visits"] - row["anonymous_approaches"]
    # Compare the recorded off-roster subtotal above before separating
    # hidden appearances. Only addressable handles can identify a patient.
    actions, outcomes, attempts, confirmations = (row.get(k, 0) for k in UNIDENTIFIED)
    anonymous = row["anonymous_started"]
    if (not 0 <= confirmations <= attempts <= anonymous
            or not 0 <= outcomes <= actions <= row["direct_interventions"]
            or outcomes > row["resident_rescues"]
            or actions - outcomes > row["direct_interventions"] - row["successful_rescues"]
            or attempts > actions or confirmations > outcomes
            or attempts - confirmations > actions - outcomes
            or bool(attempts) != bool(actions) or bool(confirmations) != bool(outcomes)
            or anonymous > attempts + row["anonymous_approaches"]
            or bool(anonymous) != bool(row["anonymous_approaches"] + actions)):
        raise ValueError("Inconsistent anonymous intervention counts")
    adjusted = dict(row, attempted=row["attempted"] - attempts, confirmed=row["confirmed"] - confirmations,
                    resident_rescues=row["resident_rescues"] - outcomes,
                    direct_interventions=row["direct_interventions"] - actions,
                    successful_rescues=row["successful_rescues"] - outcomes)
    if (row["successful_rescues"] != row["player_rescues"] + row["resident_rescues"]
            or row["successful_rescues"] > row["direct_interventions"]
            or trips < 0
            or not distinct <= adjusted["confirmed"] <= adjusted["attempted"] <= named <= row["started"] <= row["seen"]
            or adjusted["attempted"] - adjusted["confirmed"] > adjusted["direct_interventions"] - adjusted["successful_rescues"]
            or not distinct <= row["patients_targeted"] <= named
            or row["several_helpers"] > row["patients_targeted"]
            or row["patients_targeted"] + row["several_helpers"] > named
            or bool(row["patients_targeted"]) != bool(named)
            or named > adjusted["attempted"] + trips or bool(trips) and not named
            or row["players_treated"] > seats):
        raise ValueError("Inconsistent injuries and treatment attempts")
    for distinct_key, total_key in (("players_treated", "player_rescues"), ("residents_treated", "resident_rescues"),
                                    ("attempted", "direct_interventions"), ("confirmed", "successful_rescues")):
        if adjusted[distinct_key] > adjusted[total_key] or bool(adjusted[distinct_key]) != bool(adjusted[total_key]):
            raise ValueError("Inconsistent distinct treatments")


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    if any(data.keys() != plan.arms.keys() for data in (blocks, cells, totals)):
        raise ValueError("Missing coverage arm")
    result = {}
    for arm, rows in blocks.items():
        if rows.keys() != {str(s) for s in plan.seeds} or rows.keys() != cells[arm].keys():
            raise ValueError("Missing coverage room")
        total = Counter()
        for seed, row in rows.items():
            validate(row, cells[arm][seed], plan.seats, timed=panel == "response")
            total.update(row)
        source = totals[arm]["counts"]
        if (any(total[k] != source[k] for k in (*CHECKS, "villagers")) or source["care_games"] != len(rows)
                or abs(total["civilian_seconds"] - source["civilian_seconds"]) > EPS * len(rows)):
            raise ValueError("Different treatment or population")
        distinct = total["players_treated"] + total["residents_treated"]
        if panel == "response":
            total["off_roster_rescues"] = total["resident_rescues"]
            total["resident_rescues"] -= total["anonymous_successes"]
        identified = total["successful_rescues"] - total["anonymous_successes"]
        result[arm] = dict(**total, distinct_treated=distinct, repeats=identified - distinct,
                           rooms=len(rows), rooms_with_treatment=sum(r["confirmed"] > 0 for r in rows.values()))
    return dict(arms=stats.rounded(result))


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(care, play, stats))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__])
