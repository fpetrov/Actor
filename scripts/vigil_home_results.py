"""Closed public projections of scripted encounters, without access to private logs.

These checks cover what a reader can actually verify from the released counts.
The runner separately checks deliveries, commands and raw Unity logs.
"""
from __future__ import annotations
import re


def integer(low=0, high=9999):
    return lambda v: type(v) is int and low <= v <= high


def measure(high, low=0):
    return lambda v: type(v) in (float, int) and low <= v <= high


def boolean(v):
    return type(v) is bool


def matches(schema, value):
    """Require exact JSON shapes. Python's True == 1 is unsafe for receipt counts."""
    if callable(schema):
        return schema(value)
    if type(schema) is not type(value):
        return False
    if isinstance(schema, dict):
        return schema.keys() == value.keys() and all(matches(s, value[k]) for k, s in schema.items())
    if isinstance(schema, list):
        return len(schema) == len(value) and all(matches(s, v) for s, v in zip(schema, value))
    return schema == value


def street(name, event):
    direct = name.startswith(("kit-", "first-"))
    effect = {"walk": "walked", "named": "walked", "chat": "walked", "quick": "walked",
              "kit": "bandage", "order": "order", "bell": "bell", "mill": "at_place", "detour": "at_place"}
    row = dict(delay_s=measure(8), contact_px=integer(), first_replied=True if direct else boolean,
               answers=int(event in ("chat", "quick", "resume", "passing", "hello")),
               accepted=int(event in effect or event == "cancel") + int(event == "detour"),
               local_effects=[effect[event]] if event in effect else [])
    if direct and event != "walk":
        row.update(starting_coins={"short": 1, "packed": 0, "kit": 3}[event], carried_kit=event == "packed",
                   declined=int(event == "short"), ready=int(event == "packed"))
    if event in ("chat", "quick", "resume"):
        row["typing_px"] = measure(31)
    if event in ("chat", "quick"):
        row["waited_s"] = measure(5, 3) if event == "chat" else lambda v: measure(2.5)(v) and v < 2.5
    if event in ("chat", "quick", "detour"):
        row["same_speaker"] = True
    if event in ("walk", "named", "chat", "quick"):
        row.update(leader_px=integer(90), volunteer_px=integer(28), gap_px=measure(45), released=True)
    elif event in ("mill", "detour"):
        row.update(start_px=integer(101), caller_px=measure(40), volunteer_px=measure(40))
    elif event == "resume":
        row["resumed_px"] = integer(52)
    elif event == "cancel":
        row.update(start_px=integer(61), released_px=integer(60))
    elif event == "kit":
        row.update(stocked=True, reported=True)
    elif event == "order":
        row["delivered"] = True
    elif event == "bell":
        row["caller"] = True
    return row


def projection(name, group, event):
    if group == "street":
        return street(name, event)
    if group == "rehearsal":
        return dict(guest=3, agents=[integer(0, 4)] * 3, residents=integer(), reply_phrases=integer(0, 3),
                    next_s=[lambda v: v is None or measure(9)(v)] * 3)
    if group == "where":
        public = event == "public"
        return dict(heard=4 if public else 2, replies=1, delay_s=measure(9 if public else 6),
                    stop_confirmed=event != "spawn", near_frames=0 if event == "spawn" else integer(2))
    if group == "share":
        spare = int(event == "spare")
        return dict(heard=2, replies=1, delay_s=measure(3), contact_px=measure(11), start=1 + spare,
                    kept=1, received=spare, laid=spare)
    if group == "floor":
        active = name.endswith("-after")
        row = dict(turns=integer(1, 12), speakers=integer(1, 3), questions=int(active),
                   shortest_s=lambda v: v is None or measure(45.5)(v))
        if active:
            row.update(shortest_s=measure(45.5, .65), question_s=measure(38, 23), quiet_s=measure(38.5, 9),
                       delay_s=measure(8, .7), reply="basis_guess" if event == "basis" else "caution")
        return row
    if group == "sighting":
        invited = event == "invited"
        row = dict(distances_px=[integer(0, 50 if invited else 75), integer(77), integer(77)],
                   private_sights=1, other_sights=0, day=lambda v: v in ("call", "talk"),
                   public_council=1, witness_called=boolean, delay_s=measure(6))
        if invited:
            row["trip"] = dict(start_px=integer(90, 144), moved_px=integer(40), accepted=1, altar=1,
                               waited_s=measure(4, 2))
        return row
    if group == "escape":
        span = dict(observed_s=measure(20), longest_still_s=measure(2.5))
        return dict(initial_px=integer(), visible_pursuit_px=measure(9999, 60), start_to_door_px=measure(9999),
                    briefing=event == "patrol", first_motion_s=measure(2.5), max_motion_px=integer(101),
                    mobile=span, near_beast=span, near_workshop=span)
    raise ValueError("Unrecognized home exercise")


def consistent(group, event, row):
    if group == "escape":
        spans = [row[k] for k in ("mobile", "near_beast", "near_workshop")]
        door = row["start_to_door_px"]
        return (row["first_motion_s"] < 2.5 and row["visible_pursuit_px"] > 60
                and row["mobile"]["observed_s"] >= 10 and row["near_beast"]["observed_s"] > 0
                and (event != "workshop" or door <= 45) and (event != "patrol" or door > 45)
                and (event == "patrol" or row["near_workshop"]["observed_s"] > 0)
                and all(s["longest_still_s"] <= s["observed_s"] and s["longest_still_s"] < 2.5 for s in spans))
    if group == "rehearsal":
        return row["reply_phrases"] <= sum(t is not None for t in row["next_s"]) <= sum(row["agents"])
    if group == "floor":
        n = row["turns"]
        return (row["speakers"] <= n <= 4 * row["speakers"] and (n == 1) == (row["shortest_s"] is None)
                and (not row["questions"] or n >= 3 and row["speakers"] >= 2
                     and row["quiet_s"] <= row["question_s"] + .51 and row["shortest_s"] <= row["delay_s"]))
    return event != "cancel" or row["released_px"] < row["start_px"]


def verify(checks, cases):
    from vigil_practice import CASES

    if type(checks) is not dict or type(cases) is not dict or not checks or checks.keys() != cases.keys():
        raise ValueError("Different home exercises")
    for name, row in checks.items():
        if name not in CASES or not matches(list(CASES[name]), cases[name]):
            raise ValueError("Unknown home exercise or draw")
        group, event, _ = CASES[name]
        if not matches(projection(name, group, event), row) or not consistent(group, event, row):
            raise ValueError(f"Invalid public home measurements for {name}")


CROWD = ("vigil-crowd-early", "vigil-crowd-slots")
CROWD_POLICY = {"actor_vigil.neighbours", "actor_vigil.initiative"}
CROWD_SOURCES = CROWD_POLICY | {
    "__main__", "actor_vigil.dialogue", "actor_vigil.social", "actor_vigil.social_memory",
    "actor_vigil.strategy", "actor_vigil.street", "play_vigil", "vigil_room", "vigil_street_check",
    "vigil_study", "actor_research.artifacts"}


def crowd_opening(row):
    """The visitor hears a subset of the traffic and may hear no response."""
    schema = dict(offers=integer(), offers_before_1_5s=integer(), close_offers=integer(),
                  replies=integer(), first_reply_s=lambda t: t is None or measure(5)(t) and t < 5,
                  from_first=integer(), visitor_heard=integer(), visitor_close=integer(),
                  listeners_with_close=integer(0, 8), moved_48px=integer(0, 7))
    return (matches(schema, row)
            and row["offers_before_1_5s"] <= row["offers"]
            and row["close_offers"] <= max(0, row["offers"] - 1)
            and row["from_first"] <= row["replies"] <= row["visitor_heard"]
            and (row["first_reply_s"] is None) == (row["replies"] == 0)
            and row["visitor_close"] <= max(0, row["visitor_heard"] - 1)
            and (not row["visitor_close"] or row["listeners_with_close"] > 0))


def sha(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def verify_crowd(entries, manifests, configs, reports):
    from actor_research import artifacts

    names = {name for name, conf in configs.items() if name in CROWD or conf.get("study") == "vigil.crowd.v1"}
    if not names:
        return
    first, second = CROWD
    if (names != set(CROWD) or artifacts.digest(configs[first]) != artifacts.digest(configs[second])
            or entries[first].get("entry_code") != entries[second].get("entry_code")):
        raise ValueError("Missing or mismatched eight-seat comparison")
    for name in names:
        config, report, manifest = configs[name], reports[name], manifests[name]
        if (entries[name]["status"] != "pilot" or set(manifest["files_sha256"]) != {"config.json", "report.json"}
                or manifest["source_sha256"].keys() != CROWD_SOURCES
                or not matches(dict(study="vigil.crowd.v1", build=dict(assembly=sha, executable=sha),
                                    profiles=[sha]*7, seed=2632, guests=8, channels="personal",
                                    prompts=["open", "named"], seconds=5, close_s=.6), config)
                or len(set(config["profiles"])) != 7
                or not matches(dict(config_sha256=artifacts.digest(config),
                                    results=dict(open=crowd_opening, named=crowd_opening)), report)):
            raise ValueError("Invalid public eight-seat measurements")
    source, comparison = (manifests[name]["source_sha256"] for name in CROWD)
    if {k for k in source if source[k] != comparison[k]} != CROWD_POLICY:
        raise ValueError("The eight-seat study must change only the timing policy")


DELAYED = ("vigil-delayed-before", "vigil-delayed")
DELAYED_SOURCES = (CROWD_SOURCES - {"actor_vigil.street"}) | {"vigil_audit"}


def verify_delayed(entries, manifests, configs, reports):
    """Keep every response including zero or several, with an independently audited opening."""
    from actor_research import artifacts

    names = {n for n, c in configs.items() if n in DELAYED or c.get("study") == "vigil.delayed.v1"}
    if not names:
        return
    first, second = DELAYED
    if names != set(DELAYED) or artifacts.digest(configs[first]) != artifacts.digest(configs[second]):
        raise ValueError("Inconsistent delayed openings")

    def times(v):
        return type(v) is list and len(v) <= 3 and all(integer(0, 10000)(t) for t in v) and v == sorted(v)

    def measurement(gap):
        return dict(youngest_ms=integer(gap, gap + 1000), oldest_ms=integer(gap, gap + 1000),
                    own_ms=times, visitor_ms=times, moved=integer(0, 3))

    for name in DELAYED:
        cfg, manifest, report = configs[name], manifests[name], reports[name]
        if (entries[name]["status"] != "pilot" or set(manifest["files_sha256"]) != {"config.json", "report.json"}
                or manifest["source_sha256"].keys() != DELAYED_SOURCES
                or not matches(dict(study="vigil.delayed.v1", build=dict(assembly=sha, executable=sha),
                                    profiles=[sha] * 3, seed=2632, guests=4, channels="personal",
                                    gaps_ms=[1200, 1800], end_ms=7300, prompt="hello"), cfg)
                or len(set(cfg["profiles"])) != 3
                or not matches(dict(config_sha256=artifacts.digest(cfg), logs_sha256=sha,
                                    totals=dict(rooms=2, guests=8, guest_errors=0, authority_errors=0, affected_rooms=0),
                                    results={str(gap): measurement(gap) for gap in cfg["gaps_ms"]}), report)):
            raise ValueError("Invalid delayed opening")
        for row in report["results"].values():
            if (row["youngest_ms"] > row["oldest_ms"] or len(row["visitor_ms"]) > len(row["own_ms"])
                    or any(t < row["youngest_ms"] for t in row["own_ms"])):
                raise ValueError("Unexpected timing or number of heard replies")
    original, treatment = (manifests[n]["source_sha256"] for n in DELAYED)
    if {k for k in original if original[k] != treatment[k]} != {"actor_vigil.neighbours"}:
        raise ValueError("Only change the local timing of replies")
