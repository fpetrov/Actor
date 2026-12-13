"""Check the installed home-game policy using muted, local, scripted encounters.

This is a separate cohort from the original installed checks. The guest sends
ordinary commands. Only the two full rehearsals require a terminal outcome.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace

from actor_research import artifacts as files
from actor_runtime import __version__
from actor_vigil import strategy

import play_vigil
import vigil_audit
import vigil_checks
import vigil_conversation_check as council
import vigil_escape_check as escape
import vigil_floor_check as floor
import vigil_matrix
import vigil_play_stats
import vigil_room
import vigil_share_check as share
import vigil_sighting_check as sight
import vigil_street_check as street
import vigil_study
import vigil_where_check as where


# Deliberately do not discover cases from the disk or the public report.
CASES = {name: ("street", name, 2632) for name in (
    "chat", "quick", "resume", "named", "detour", "kit", "passing", "walk", "mill",
    "cancel", "order", "bell", "hello")}
CASES.update({f"first-{role}-{event}": ("street", event, seed)
              for role, seed in (("wolf", 2607), ("vampire", 2609)) for event in ("walk", "kit")})
CASES.update({
    "kit-funded": ("street", "kit", 2632),
    "kit-short": ("street", "short", 2632),
    "kit-packed": ("street", "packed", 2632),
    "sight-far": ("sighting", "far", 2632),
    "sight-near": ("sighting", "near", 2614),
    "sight-invited": ("sighting", "invited", 2614),
    "herbalist-shop": ("escape", "shop", 2632),
    "herbalist-workshop": ("escape", "workshop", 2620),
    "herbalist-patrol": ("escape", "patrol", 2614),
    "questions-first": ("rehearsal", "questions", 2602),
    "questions-second": ("rehearsal", "questions", 2614),
})
CASES.update({f"{topic}-{version}": ("floor", topic, 2632)
              for topic in ("basis", "opinion") for version in ("before", "after")})
CASES.update({f"where-{event}": ("where", event, 2632) for event in ("spawn", "mill", "public")})
CASES.update({f"share-{event}": ("share", event, 2632) for event in ("spare", "last")})
SOURCES = [play_vigil, street, council, escape, sight, floor, where, share, vigil_play_stats, vigil_checks,
           vigil_room, vigil_audit, vigil_matrix, vigil_study, strategy, files]


def plan(player):
    vigil_checks.check_runtime(vigil_room.ROOT)
    vigil_checks.check_runtime(vigil_room.ROOT, isolated=True)
    return dict(study="vigil.practice.v1", runtime=__version__, build=vigil_study.identify(player),
                source=vigil_matrix.source(), runner=files.checksum(__file__),
                helpers={m.__name__: files.checksum(m.__file__) for m in SOURCES},
                profiles=[p.sha256 for p in strategy.varied(3)],
                controls=[p.sha256 for p in strategy.varied(3, follow_up=False)],
                cases={name: list(spec) for name, spec in CASES.items()},
                seats=4, channels="personal", timeout_seconds=420)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def count(row, key):
    value = row[key]
    check(type(value) is int and 0 <= value < 10_000, f"Invalid {key}")
    return value


def measure(row, key, limit=9999):
    value = row[key]
    check(type(value) in (int, float) and 0 <= value <= limit, f"Invalid {key}")
    return value


def addressed(name):
    return name.startswith(("first-", "kit-"))


def street_result(case, seed, r, *, first):
    check(r["case"] == case and count(r, "seed") == seed and count(r, "recipients") == 3
          and count(r, "echoes") == 1, "Different street exercise")
    check(type(r["first_replied"]) is bool and r["first_addressed"] is first
          and (not first or r["first_replied"]), "Wrong first respondent")
    counts = r["local_counts"]
    answers = count(counts, "answers")
    accepted = count(counts, "accepted")
    expected = 0 if case in ("hello", "resume", "passing", "short", "packed") else 2 if case == "detour" else 1
    check(answers == int(case in ("chat", "quick", "resume", "passing", "hello")) and accepted == expected,
          "Unconfirmed street dialogue")
    data = dict(delay_s=measure(r, "delay_s", 8), contact_px=count(r, "contact_px"),
                answers=answers, accepted=accepted, first_replied=r["first_replied"])
    action = {"walk": "walked", "named": "walked", "chat": "walked", "quick": "walked", "kit": "bandage",
              "order": "order", "bell": "bell", "mill": "at_place", "detour": "at_place"}.get(case)
    check(r["local_effects"] == ([action] if action else []), "The volunteer did not confirm the action")
    data["local_effects"] = r["local_effects"]
    if first:
        check(count(counts, "declined") == int(case == "short") and count(counts, "ready") == int(case == "packed"),
              "Wrong decision on a named request")
        if case != "walk":
            check(count(r, "starting_coins") == {"short": 1, "packed": 0, "kit": 3}[case]
                  and r["carried_kit"] is (case == "packed"), "Wrong starting supplies")
            data.update(starting_coins=r["starting_coins"], carried_kit=r["carried_kit"],
                        declined=counts["declined"], ready=counts["ready"])
        if case in ("short", "packed"):
            check(r["answer"] == ("decline" if case == "short" else "ready") and not count(r, "other_answers"),
                  "Expected exactly one appropriate answer")
    if case in ("chat", "quick", "resume"):
        data["typing_px"] = measure(r, "typing_px", 31)
    if case in ("chat", "quick"):
        data["waited_s"] = measure(r, "waited_s", 5)
        check(data["waited_s"] >= 3 if case == "chat" else data["waited_s"] < 2.5, "Wrong typing window")
    if case in ("chat", "quick", "detour"):
        check(r["same_speaker"] is True, "Speaker changed mid-conversation")
        data["same_speaker"] = True
    if case in ("walk", "named", "chat", "quick"):
        check(r["released"] is True and count(r, "leader_px") >= 90 and count(r, "volunteer_px") >= 28,
              "Missing movement or release")
        data.update(leader_px=r["leader_px"], volunteer_px=r["volunteer_px"],
                    gap_px=measure(r, "gap_px", 45), released=True)
    elif case in ("mill", "detour"):
        check(r["arrived"] is True and count(r, "start_px") > 100, "Missing rendezvous")
        data.update(start_px=r["start_px"], caller_px=measure(r, "caller_px", 40),
                    volunteer_px=measure(r, "volunteer_px", 40))
    elif case == "resume":
        check(count(r, "resumed_px") >= 52, "The volunteer did not resume")
        data["resumed_px"] = r["resumed_px"]
    elif case == "cancel":
        check(count(r, "start_px") > count(r, "released_px") >= 60, "No early release")
        data.update(start_px=r["start_px"], released_px=r["released_px"])
    elif case == "kit":
        check(count(r, "remaining_coins") == 0 and r["stocked"] is True and r["reported"] is True,
              "Missing bandage or local confirmation")
        data.update(stocked=True, reported=True)
    elif case == "order":
        check(r["delivered"] is True, "Missing order")
        data.update(delivered=True)
    elif case == "bell":
        check(r["council"] is True and r["caller"] is True, "Council called by another participant")
        data.update(caller=True)
    return data


def questions(seed, r):
    check(r["schema"] == "vigil.local-debrief.v1" and r["scripted"] is True and count(r, "seed") == seed
          and type(r["councils"]) is list and r["councils"] and type(r["exchanges"]) is list and r["exchanges"],
          "Unexpected guest")
    first, flow = r["councils"][0], r["exchanges"][0]
    n = len(council.PROMPTS)
    check(first["confirmed"] is True and flow["confirmed"] is True and count(first, "human") == n
          and count(first, "day") == count(flow, "day") == 1 and count(flow, "invitations") == n
          and not count(flow, "continued") and not count(flow, "unknown"), "Incomplete discussion")
    agents = first["agents"]
    check(type(agents) is list and len(agents) == 3 and all(type(a) is int and 0 <= a <= 4 for a in agents),
          "Invalid agent counts")
    windows = r["windows"]
    check(type(windows) is list and len(windows) == n and all(type(w) is list for w in windows)
          and sum(map(len, windows)) <= sum(agents), "Wrong number of questions or responses")
    for w in windows:
        ages = [measure(turn, "delay_s", 9) for turn in w]
        check(ages == sorted(ages), "Replies out of order")
    firsts = [w[0] for w in windows if w]
    replies = council.matching(windows)
    check(count(flow, "next_within_9s") == len(firsts) == n - count(flow, "quiet")
          and count(flow, "reply_phrases") == replies, "Guest and agents disagree")
    return dict(guest=n, agents=agents, residents=count(first, "residents"), reply_phrases=replies,
                next_s=[measure(w[0], "delay_s", 9) if w else None for w in windows])


def whereabouts(event, seed, row):
    group = event == "public"
    check(row["event"] == event and count(row, "seed") == seed and count(row, "replies") == 1
          and row["matched"] is (not group) and row["voice"] == ("council" if group else "talk")
          and count(row, "heard") == (4 if group else 2), "Unconfirmed question or reply")
    delay = measure(row, "delay_s", 9 if group else 6)
    result = dict(heard=row["heard"], delay_s=delay, replies=1)
    check((row["trip"] is not None) == (event == "mill"), "Unexpected meeting")
    if event == "spawn":
        check(row["place"] == "" and row["response"] == "no_stop" and row["approach"] is False
              and count(row, "frames") == 0, "Invented a visit at spawn")
    else:
        check(row["place"] in where.dialogue.LANDMARKS and row["response"] == "last_stop"
              and row["approach"] is True and count(row, "frames") >= 2, "No evidence of that visit")
        if event == "mill":
            trip = row["trip"]
            check(row["place"] == "mill" and trip["arrived"] is True and count(trip, "start_px") > 100
                  and max(count(trip, "volunteer_px"), count(trip, "caller_px")) <= 40,
                  "Missing trip to the mill")
    # No names, handles or routes in the published summary.
    return dict(**result, stop_confirmed=event != "spawn", near_frames=row["frames"])


def assess(name, row):
    group, event, seed = CASES[name]
    if group == "street":
        return street_result(event, seed, row, first=addressed(name))
    if group == "rehearsal":
        return questions(seed, row)
    if group == "where":
        return whereabouts(event, seed, row)
    if group == "share":
        spare = int(event == "spare")
        check(row["event"] == event and count(row, "seed") == seed and count(row, "start") == 1 + spare
              and row["response"] == ("lay" if spare else "no_spare")
              and count(row, "heard") == 2 and count(row, "replies") == 1, "Unexpected exchange")
        check(count(row, "kept") == 1 and count(row, "received") == spare
              and not count(row, "others") and not count(row, "unclaimed"), "Wrong final stock")
        check(count(row, "requested") == 1 and count(row, "accepted") == spare
              and count(row, "declined") == 1 - spare and count(row, "laid") == spare,
              "Home debrief differs from the physical exchange")
        return dict(heard=2, replies=1, delay_s=measure(row, "delay_s", 3),
                    contact_px=measure(row, "contact_px", 11), start=1 + spare, kept=1, received=spare, laid=spare)
    if group == "floor":
        check(count(row, "seed") == seed and row["topic"] == event
              and row["active"] is name.endswith("-after") and count(row, "listeners") == 4,
              "Wrong follow-up condition")
        return floor.summarize(event, row["active"], row["rows"])
    check(count(row, "seed") == seed and row["baseline"] is False, "Unexpected draw or policy")
    if group == "sighting":
        check(row["near"] is (event != "far") and row["invited"] is (event == "invited") and row["council"] is True
              and type(row["witness_called"]) is bool
              and count(row, "private_sights") == count(row, "public_council") == 1
              and not count(row, "other_sights") and row["day"] in (["call"], ["talk"])
              and all(row[k] is True for k in ("public", "heard_by_listener", "heard_by_actor")),
              "Wrong witness or recipients")
        ranges = row["distances_px"]
        check(type(ranges) is list and len(ranges) == 3 and all(type(x) is int and 0 <= x < 10_000 for x in ranges)
              and ranges[0] < 76 < min(ranges[1:]), "Invalid sight ranges")
        data = dict(distances_px=ranges, private_sights=1, other_sights=0, day=row["day"][0],
                    public_council=1, witness_called=row["witness_called"], delay_s=measure(row, "delay_s", 6))
        check(("trip" in row) == row["invited"], "Unexpected trip")
        if row["invited"]:
            trip = row["trip"]
            check(90 <= count(trip, "start_px") <= 144 and count(trip, "moved_px") >= 40
                  and count(trip, "accepted") == count(trip, "altar") == 1 and ranges[0] <= 50
                  and 2 <= measure(trip, "waited_s", 4),
                  "Missing invitation, travel or arrival before the sighting")
            data["trip"] = dict(start_px=trip["start_px"], moved_px=trip["moved_px"],
                                accepted=1, altar=1, waited_s=trip["waited_s"])
        return data
    check(group == "escape" and row["place"] == ("workshop" if event == "patrol" else event)
          and row["briefing"] is (event == "patrol") and row["follow"] is True
          and count(row, "observations") >= 2 and measure(row, "first_motion_s") < 2.5
          and measure(row, "pursuit_px") > 60 and measure(row, "visible_pursuit_px") > 60
          and count(row, "max_motion_px") > 100
          and count(row, "farthest_from_starting_beast_px") > count(row, "initial_px") + 75,
          "Invalid pursuit")
    data = dict(initial_px=row["initial_px"], visible_pursuit_px=row["visible_pursuit_px"],
                start_to_door_px=measure(row, "start_to_door_px"), briefing=row["briefing"],
                first_motion_s=measure(row, "first_motion_s", 2.5), max_motion_px=row["max_motion_px"])
    for k in ("near_beast", "near_workshop", "mobile"):
        measured = measure(row[k], "observed_s", 20)
        data[k] = dict(observed_s=measured, longest_still_s=measure(row[k], "longest_still_s", measured))
    check(data["mobile"]["observed_s"] >= 10 and data["near_beast"]["observed_s"] > 0
          and (event != "workshop" or data["start_to_door_px"] <= 45)
          and (event != "patrol" or data["start_to_door_px"] > 45)
          and (event == "patrol" or data["near_workshop"]["observed_s"] > 0)
          and (event != "shop" or row["initial_post"] == "workshop")
          and all(data[k]["longest_still_s"] < 2.5 for k in ("near_beast", "near_workshop", "mobile")),
          "Missing or stationary encounter")
    return data


async def exercise(name, folder, player):
    kind, event, seed = CASES[name]
    if kind == "street":
        await street.check(player, folder, event, seed, counts=True, first=addressed(name))
    elif kind == "rehearsal":
        await council.check(player, folder, seed)
    elif kind == "floor":
        await floor.check(player, folder, seed, event, name.endswith("-after"))
    elif kind == "where":
        await where.check(player, folder, seed, event)
    elif kind == "share":
        await share.check(player, folder, seed, event)
    else:
        args = SimpleNamespace(player=player, output=folder, seed=seed, baseline=False)
        if kind == "sighting":
            args.council, args.near, args.invited = True, event != "far", event == "invited"
            await sight.check(args)
        elif kind == "escape":
            args.place, args.follow = ("workshop" if event == "patrol" else event), True
            await escape.check(args)
        else:
            raise ValueError("Unknown exercise")


def room(root, name):
    return (name, root / name, 4, False, "personal", files.checksum(record(root, name)))


def record(root, name):
    path = root / name
    src = path / (CASES[name][0] + ".json")
    check(not path.is_symlink() and not src.is_symlink() and src.is_file(), "Missing or linked case")
    return src


def receipt(root, config, name):
    data = assess(name, files.read_json(record(root, name)))
    audit = vigil_audit.inspect([room(root, name)])
    check(audit["totals"]["affected_rooms"] == 0, "Native validation failed")
    return dict(plan=files.digest(config), logs=audit["logs_sha256"], measurements=data)


def verify(root, config, name):
    result = receipt(root, config, name)
    files.check_plan(root / name / "verified.json", result)
    return result["measurements"]


async def run(root, player, names):
    check(names and len(names) == len(set(names)) and set(names) <= CASES.keys(), "Unknown or repeated case")
    check(not root.is_symlink(), "Expected a private directory")
    config = plan(player)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    files.pin_plan(root / "plan.json", config)
    for name in names:
        folder = root / name
        check(not folder.is_symlink(), "Unexpected linked room")
        if not folder.exists():
            print("Starting", name, flush=True)
            async with asyncio.timeout(config["timeout_seconds"]):
                await exercise(name, folder, player)
            check(plan(player) == config, "The code or build changed")
            files.save(folder / "verified.json", receipt(root, config, name))
        print("Verified", name, verify(root, config, name), flush=True)


def score(root, player, output):
    check(not root.is_symlink(), "Expected a private directory")
    config = plan(player)
    files.check_plan(root / "plan.json", config)
    checks = {name: verify(root, config, name) for name in CASES}
    audit = vigil_audit.inspect([room(root, name) for name in CASES])
    check(not audit["totals"]["affected_rooms"], "Unexpected native errors")
    result = files.Run(output, config)
    result.finish(dict(config_sha256=result.config, checks=checks, logs_sha256=audit["logs_sha256"],
                       totals=audit["totals"]), [sys.modules[__name__], *SOURCES])
    files.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "score"))
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--output", type=Path)
    opts = parser.parse_args()
    if opts.mode == "run" and not opts.output:
        asyncio.run(run(opts.root, opts.player, opts.case or list(CASES)))
    elif opts.mode == "score" and opts.output and not opts.case:
        score(opts.root, opts.player, opts.output)
    else:
        parser.error("Use run with optional --case or score with a fresh --output")
