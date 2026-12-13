"""Join one in-world rumour to receipts after a completed watch."""
from collections import Counter

from actor_vigil import visits

from . import rests


METRICS = ("trips", "toward_person", "toward_bell", "trips_arrived", "trip_s", "rune_idle_s",
           "marked_field_wait_s", "quiet_delivered", "quiet_overheard", "quiet_suspected",
           "quiet_ballots", "quiet_blamed", "quiet_unconfirmed", "quiet_late")


def check_assignment(players, mode):
    armed = mode in visits.MODES
    for player in players:
        if not armed:
            if "visits" in player:
                raise ValueError("Unassigned visits")
        elif (player.get("visits") != mode or player.get("care") != mode or "field_choices" not in player
              or player.get("evicted") != 0):
            raise ValueError("Require the assigned visit policy, complete turns and measured field waits")


def _trips(p, contacts, mode, out):
    for a in p["actions"]:
        if a["goal"] != "visit":
            continue
        dest = a["destination"]
        if (mode not in visits.WALK or a["phase"] != "day" or a["day"] != 1 or a["runes"] != 3
                or type(dest) is not int or dest not in contacts | {visits.BELL}
                or type(a["visit_tick"]) is not int
                or not 330000 <= a["visit_tick"] < visits.tick(visits.end(mode in visits.LATE))
                or not rests.seconds(a["seconds"]) or type(a["ok"]) is not bool):
            raise ValueError("Impossible visit")
        out["trips"] += 1
        out["toward_bell" if dest == visits.BELL else "toward_person"] += 1
        out["trips_arrived"] += a["ok"]
        out["trip_s"] += a["seconds"]


def _receipts(people, marked, s, mode, out):
    who, subject, voice = s["target"], s["subject"], s["voice"]
    if (s["phase"] != "day" or s["choice"] != "report" or voice not in ("whisper", "aside")
            or type(who) is not int or type(subject) is not int or len({who, subject, marked}) != 3
            or who not in people or subject not in people or s.get("alternate")
            or type(s["cover_tick"]) is not int
            or not 330000 <= s["cover_tick"] < visits.tick(visits.end(mode in visits.LATE))):
        raise ValueError("Invalid quiet claim")
    out["quiet_late"] += s["cover_tick"] >= 560000
    for ref, participant in people.items():
        if ref == marked:
            continue
        hits = [e for e in participant["events"]
                if e["day"] == 1 and e["phase"] == "day" and e["voice"] == voice
                and e["source"] == marked and e["target"] == who
                and e["intent"] == "report" and e["subject"] == subject]
        if not hits:
            continue
        if len(hits) != 1 or hits[0]["echo"]:
            raise ValueError("Ambiguous delivery")
        if ref != who:
            if voice == "aside":
                raise ValueError("Private aside overheard")
            out["quiet_overheard"] += 1
            continue
        event, = hits
        out["quiet_delivered"] += 1
        out["quiet_suspected"] += event["suspect_before"] != subject and event["suspect_after"] == subject
        ballots = [a for a in participant["actions"] if a["goal"] == "vote" and a["day"] == 1 and a["ok"]]
        if ballots:
            if (len(ballots) != 1 or ballots[0]["phase"] != "voting"
                    or ballots[0]["revision"] <= event["revision"]):
                raise ValueError("Missing sequence between report and ballot")
            out["quiet_ballots"] += 1
            out["quiet_blamed"] += ballots[0]["target"] == subject


def counts(players, marked):
    mode = players[0].get("visits")
    if mode not in visits.MODES:
        raise ValueError("Unknown visit policy")
    check_assignment(players, mode)
    people = {p["ref"]: p for p in players}
    owner = people[marked]
    out = Counter(dict.fromkeys(METRICS, 0))
    out["rune_idle_s"] = owner["field_choices"]["stages"].get("day_ready", {}).get("seconds", 0.)
    out["marked_field_wait_s"] = sum(r["seconds"] for r in owner["summary"]["rests"] if r["purpose"] in rests.FIELD)
    if not rests.seconds(out["rune_idle_s"]) or out["rune_idle_s"] > out["marked_field_wait_s"] + 1e-4:
        raise ValueError("Marked pauses disagree")
    for p in players:
        if p is not owner and (any(a["goal"] == "visit" for a in p["actions"])
                               or any(s["topic"] == "covert" for s in p["speech"])):
            raise ValueError("A civilian cannot make this visit")
    _trips(owner, people.keys() - {marked}, mode, out)
    offers = [s for s in owner["speech"] if s["day"] == 1 and s["topic"] == "covert"]
    if len(offers) > 1:
        raise ValueError("Repeated first-day claim")
    if offers:
        if offers[0]["status"] == "succeeded":
            identity = ("day", "phase", "voice", "target", "choice", "subject")
            if any(s is not offers[0] and s["status"] == "succeeded"
                   and all(s[k] == offers[0][k] for k in identity) for s in owner["speech"]):
                raise ValueError("Ambiguous quiet claim")
            _receipts(people, marked, offers[0], mode, out)
        else:
            out["quiet_unconfirmed"] += 1
    return dict(out)
