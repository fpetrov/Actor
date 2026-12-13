"""Bounded native matches with one authority channel treatment and independent players."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
import signal
import sys
import time

from actor_autonomy import beliefs, director
from actor_research import artifacts, bells, care, conversations, morning, repair, standby, stats, stock, verdict
from actor_research import alerts, council_time, field_choices, markets, recovery, rests, supplements, visits
from actor_runtime import skills
from actor_vigil import visits as meetings
from actor_vigil import (aid, audience, counsel, dialogue, duties, initiative, jobs, keeper, partners,
                         sharing, social, social_learning, social_memory, strategy, testimony, training, triage, warnings)
import vigil_guides
import vigil_learning
import vigil_room
import vigil_study


ROUTES = ("both", "neither", "village", "monster")


def route_mode(options):
    mode = getattr(options, "routes", "both")
    if mode not in ROUTES or options.locked and mode != "both":
        raise ValueError("Use one route treatment")
    return "neither" if options.locked else mode


def witness_profile():
    return strategy.load(vigil_room.ROOT / "examples/vigil/witness.json")


async def play(session, options, *, policy=None, speaker=None, observer=None, witness=None):
    start = time.monotonic()
    wording = getattr(options, "dialogue", None)
    treatment = repair.settings(wording) if wording else {}
    initial = duties.read(session)
    tape = training.Tape(initial)
    offers = markets.FirstOffer() if getattr(options, "trade_cycle", False) else None
    pauses = field_choices.Observer() if offers is not None else None
    renew = route_mode(options) in ("both", tape.team)
    advisor, sources = policy or (None, None)
    selector = None if witness is None else witness.witness_selector(apply=options.witness == "guarded")
    diary = stock.Diary() if getattr(options, "stock", False) else None
    cover = standby.Observer() if getattr(options, "bell_window", False) else None
    mode = getattr(options, "endorsement", None)
    clock = council_time.Clock() if getattr(options, "discussion_seconds", None) is not None else None
    tally = None
    if mode is not None:
        plain = verdict.informal(mode, tape.team)
        treatment.update(informal=plain)
        tally = verdict.Observer(plain)
    first_jobs = getattr(options, "first_jobs", None)
    window = morning.Window(morning.Opening(tuple(first_jobs))) if first_jobs is not None else None
    if window is not None:
        treatment.update(select=window.controller.select)
    def observe(frame, view):
        if clock is not None:
            clock.observe(view)
        if offers is not None:
            offers(frame, view)
        if cover is not None:
            cover(frame, view)
        if observer is not None:
            observer(frame, view)
        if tally is not None:
            tally(frame, view)
        if diary is not None:
            diary(frame, view)
        if window is not None:
            window.observe(frame, view)

    actions = []
    aid_window = getattr(options, "aid_window", False)
    def record(d):
        if observer is not None:
            observer.record(d)
        if window is not None:
            window.controller.record(d)
        tape(d)
        x = d.before.facts
        survey = {}
        if selector is not None and d.choice == "vote" and x["day"] == 1:
            advice = selector.recent.get(x["revision"])
            if advice is not None:
                survey["supplement"] = asdict(advice)
        if d.choice == "convene":
            after = d.after.facts
            survey = dict(transition=d.observed_transition, calls=d.result.calls, status=d.result.status,
                          assigned=x["assignment"] == "bell", caller=after["called_by_self"],
                          final_day=after["day"], final_revision=after["revision"], final_phase=after["phase"])
        if aid_window and d.choice in ("approach", "rescue"):
            after = d.after.facts
            survey = dict(kit_delta=x["item.bandage"] - after["item.bandage"],
                          same_wound=after["wound"] == x["wound"])
        if cover is not None and d.choice == "rescue":
            after = d.after.facts
            survey.update(end_clock=after["clock"], end_day=after["day"], end_phase=after["phase"])
        if d.choice == "procure":
            survey = dict(deal=x["procure"], spent=x["coins"] - d.after.facts["coins"],
                          delta=conversations.supply_changes(x["procure"], x, d.after.facts),
                          mirrors=d.after.facts["item.mirrorcharm"] - x["item.mirrorcharm"])
        if d.choice in ("share_give", "share_take"):
            survey = dict(stock_before=x["item.bandage"], exchange_peer=x["exchange_ref"],
                          promise=x["exchange_receipt"], final_revision=d.after.facts["revision"],
                          stock_delta=d.after.facts["item.bandage"] - x["item.bandage"])
        if "warning_hold" in x:
            survey["warning_hold"] = x["warning_hold"]
        if d.choice == "recover":
            survey["self_care"] = recovery.receipt(d)
        if d.choice == "visit":
            survey.update(destination=x["visit_target"], visit_tick=meetings.tick(x["clock"]), runes=x["runes"])
        actions.append({"goal": d.choice, "phase": x["phase"], "revision": x["revision"],
                        **survey,
                        "job": d.result.job, "generation": d.before.generation, "segment": d.segment,
                        "renews": d.renews, "can_renew": d.can_renew, "incident": d.incident,
                        "day": x["day"], "ok": d.result.status == "succeeded" and d.result.confirmed > 0,
                        "reason": d.result.reason, "patient": x["patient"], "heard_id": x["heard_id"],
                        "redirected": bool(x.get("redirected")), "reclaimed": bool(x.get("expired_offer")),
                        "escort": x["escort"] if d.choice == "accompany" else 0,
                        "avoided": x.get("avoid_id", 0) if d.choice == "avoid" else 0,
                        "backup": bool(x.get("bell_backup") and d.choice in ("assemble", "convene")),
                        "target": x["vote_ref"] if d.choice == "vote" else 0,
                        "seconds": d.result.elapsed})
    if speaker is not None and advisor is not None:
        raise ValueError("Use one speech selector at a time")
    try:
        driver, view = await social.participate(session, seconds=options.seconds, memory=options.memory,
            conduct=getattr(options, "conduct", "standard"), record_pause=pauses,
            **treatment,
            choice=selector if selector is not None else advisor if speaker is None else speaker,
            communicate=not options.silent, renew=renew, record=record, convene=not options.no_bell,
            observe=observe if any((diary, window, tally, cover, offers)) or observer is not None else None)
    finally:
        if isinstance(speaker, vigil_guides.LiveSpeaker):
            await speaker.close()
    metrics = speaker.gate.metrics if isinstance(speaker, vigil_guides.LiveSpeaker) else (
        speaker.metrics if speaker is not None else None)
    final = driver.env.read()
    rows, labels = tape.close(final)
    summary = vigil_study.participant_summary(driver, tape, time.monotonic() - start, final)
    book = view.book
    if book is None:
        raise RuntimeError("Missing owner-only perception")
    if view.initiative.audience is not None:
        view.profile.update({"audience_" + k: n for k, n in view.initiative.audience.metrics.items()})
    return stats.rounded({
        "economy": True,
        "stock_deltas": True,
        "councils": [dict(day=day, revision=revision, own=own)
                     for day, (revision, own) in view.councils.items()],
        "convene_transitions": driver.activity.observed_transitions["convene"],
        "self_transitions": driver.activity.observed_transitions["recover"],
        "assignment_day": book.day,
        "care": getattr(options, "conduct", "standard"),
        **({"visits": options.conduct} if getattr(options, "conduct", None) in meetings.MODES else {}),
        **({"market_sample": {"first": offers.first, "trade": initial.facts["trade"]}} if offers is not None else {}),
        **({"field_choices": pauses.export()} if pauses is not None else {}),
        **({"aid_window": True} if aid_window else {}),
        **({"warning": view.warning.rows} if view.warning else {}),
        **({"bell_window": cover.rows} if cover is not None else {}),
        **({"stock": diary.rows} if diary else {}),
        **({"verdict": tally.export()} if tally else {}),
        **({"council_clock": clock.seen} if clock else {}),
        **({"witness": {"mode": options.witness, "profile": witness.encode().decode()}} if witness else {}),
        **({"morning": window.export(), "first_jobs": first_jobs} if window is not None else {}),
        **({"dialogue": wording} if wording else {}),
        "routes": {"enabled": renew, "eligible": driver.activity.renewable_stops,
                   "retried": driver.activity.replanned, "finished": driver.activity.replanned_ok},
        **({"advice": advisor.decisions, "sources": dict(sources)} if advisor is not None else {}),
        **({"inference": dict(metrics)} if metrics is not None else {}),
        "ref": book.me, "summary": summary, "actions": actions, "learn": training.records(rows, labels),
        "speech": view.initiative.log, "events": list(book.events), "profile": dict(view.profile),
        "assignment": book.assignment, "allies": sorted(book.allies), "evicted": book.counts["missed"],
        "estimates": book.estimates, "suspect": book.suspect(),
    })


def retry_limit(n):
    if type(n) is not int or not 0 <= n <= 2:
        raise ValueError("Allow zero, one or two repeat lobby starts")
    return n


def failed_logs(path, guest):
    """Retain a digest, never paths or log lines, in the private attempt record."""
    if not path.is_dir() or path.is_symlink():
        raise ValueError("Expected a local lobby log folder")
    logs = sorted(path.iterdir())
    if not logs or any(p.is_symlink() or not p.is_file() or p.suffix != ".log" for p in logs):
        raise ValueError("Unexpected lobby files")
    seats = {p.name for p in logs if p.name.startswith("seat-")}
    hosts = [p for p in logs if p.name not in seats and p.name != "broker.log"]
    if (not (path / "broker.log").is_file() or len(hosts) > 1
            or guest > 1 and (not hosts or any(p.stat().st_size == 0 for p in logs if p.name != "broker.log"))
            or len({(p.stat().st_dev, p.stat().st_ino) for p in logs}) != len(logs)):
        raise ValueError("Unexpected lobby process logs")
    if seats != {f"seat-{i}.log" for i in range(1, guest)} or any(vigil_room.first_native_error(p) for p in logs):
        raise ValueError("Guest already logged or native errors found in lobby")
    return artifacts.digest({p.name: artifacts.checksum(p) for p in logs})


def check_lobby(root, seed, seats, limit):
    """A completed attempt journal must account for every saved pre-connection failure."""
    receipt = root / f"lobby-{seed}.json"
    found = {p.name for p in root.glob(f"interrupted-{seed}-*")}
    if not retry_limit(limit):
        if found or receipt.is_symlink() or receipt.exists():
            raise ValueError("Undeclared repeat lobby starts")
        return
    if receipt.is_symlink() or not receipt.is_file():
        raise ValueError("Missing lobby journal")
    attempts = artifacts.read_json(receipt)
    if (type(attempts) is not list or len(attempts) > limit
            or found != {f"interrupted-{seed}-{i+1}" for i in range(len(attempts))}):
        raise ValueError("Unexpected lobby attempts")
    for i, row in enumerate(attempts, 1):
        folder = root / f"interrupted-{seed}-{i}"
        guest = row.get("guest") if type(row) is dict else None
        record = folder / "attempt.json"
        if (type(guest) is not int or not 1 <= guest <= seats or folder.is_symlink() or record.is_symlink()
                or not record.is_file() or {p.name for p in folder.iterdir()} != {"attempt.json", "logs"}
                or artifacts.digest(row) != artifacts.digest(artifacts.read_json(record))
                or artifacts.digest(row) != artifacts.digest(dict(guest=guest, status=-13, stage="bridge connection",
                                                                 logs=failed_logs(folder / "logs", guest)))):
            raise ValueError("Inconsistent pre-connection failure record")


@asynccontextmanager
async def lobby(args, root, seed):
    """A repeat is allowed only before this context has yielded to the game."""
    limit = retry_limit(getattr(args, "lobby_retries", 0))
    output = root / f"room-{seed}"
    attempts = []
    while True:
        joined = False
        try:
            async with vigil_room.room(args.player, output, seats=args.seats,
                                       seed=seed, channels=args.channels) as sessions:
                joined = True
                if limit:
                    artifacts.save(root / f"lobby-{seed}.json", attempts)
                yield sessions
            return
        except vigil_room.GuestExit as exc:
            # The room context has already closed every child and bridge. Keep
            # timeouts, runtime errors, user cancellation and later exits fatal.
            if (joined or len(attempts) >= limit or exc.stage != "bridge connection"
                    or getattr(signal, "SIGPIPE", None) != 13 or exc.status != -13
                    or not 1 <= exc.number <= args.seats):
                raise
            digest = failed_logs(output, exc.number)
            dest = root / f"interrupted-{seed}-{len(attempts)+1}"
            dest.mkdir(mode=0o700, exist_ok=False)
            output.rename(dest / "logs")
            row = dict(guest=exc.number, status=exc.status, stage=exc.stage, logs=digest)
            artifacts.save(dest / "attempt.json", row)
            attempts.append(row)
            print(f"Vigil guest {exc.number} exited before connecting. Retrying lobby {len(attempts)}/{limit}",
                  flush=True)


async def run(args, *, bundle=None):
    if (not 1 <= len(args.seeds) <= 48 or len(set(args.seeds)) != len(args.seeds)
            or any(not 0 <= k < 2**31 for k in args.seeds) or not 10 <= args.seconds <= 900):
        raise ValueError("Use 1–48 different seeds and 10–900 seconds per natural watch")
    config = {"study": "vigil.social.v2", "seats": args.seats, "seeds": args.seeds,
              "memory": args.memory, "silent": args.silent, "renew": route_mode(args) != "neither",
              "convene": not args.no_bell, "channels": args.channels, "seconds": args.seconds,
              "build": vigil_study.identify(args.player)}
    if limit := retry_limit(getattr(args, "lobby_retries", 0)):
        config["lobby_retries"] = limit
    if getattr(args, "conduct", "standard") != "standard":
        config["conduct"] = args.conduct
    if getattr(args, "stock", False):
        config["stock"] = True
    if getattr(args, "aid_window", False):
        config["aid_window"] = True
    if getattr(args, "bell_window", False):
        config["bell_window"] = True
    rotate = getattr(args, "trade_cycle", False)
    if rotate:
        config["trade_cycle"] = True
    if config.get("conduct") in meetings.MODES and (
            not rotate or args.silent or args.channels != "personal" or args.seats != 4):
        raise ValueError("Measure visits in speaking four-person rooms with rotating professions")
    if getattr(args, "endorsement", None) is not None:
        if args.endorsement not in verdict.MODES or args.silent or args.channels == "local":
            raise ValueError("Endorsement comparison requires a speaking council")
        config["endorsement"] = args.endorsement
    if getattr(args, "discussion_seconds", None) is not None:
        if "endorsement" not in config:
            raise ValueError("Record verdicts when measuring discussion")
        config["discussion_seconds"] = council_time.duration(args.discussion_seconds)
    first_jobs = getattr(args, "first_jobs", None)
    if first_jobs is not None:
        config["first_jobs"] = list(morning.Opening(tuple(first_jobs)).choices)
    if getattr(args, "dialogue", None):
        if args.dialogue not in repair.MODES or args.silent or args.channels == "meeting":
            raise ValueError("Dialogue requires an enabled local channel and a named treatment")
        config["dialogue"] = args.dialogue
    if route_mode(args) in ("village", "monster"):
        config["routes"] = route_mode(args)
    witness = None
    if getattr(args, "witness", None) is not None:
        if (args.witness not in supplements.MODES or bundle is not None or getattr(args, "guide", None)
                or args.seats != 4 or args.memory != "evidence" or args.silent or args.channels != "personal"
                or config.get("endorsement") != "formal" or getattr(args, "conduct", "standard") != "standard"
                or first_jobs or args.no_bell or getattr(args, "dialogue", None)):
            raise ValueError("Require four evidence players with formal endorsements and no other policy")
        witness = witness_profile()
        config.update(witness=args.witness, witness_profile=witness.sha256)
    if bundle is None and getattr(args, "guide", None):
        engine = vigil_guides.model([args.guide], args.local, args.device)
        bundle = vigil_guides.Bundle(args.guide, decisions=args.decisions, fitted=args.fitted, test=args.seeds,
                                     build=config["build"], seats=args.seats, engine=engine)
    startup = None
    if bundle is not None:
        if args.silent:
            raise ValueError("Use a communicating treatment with a social strategy")
        startup = bundle.prepare()
        config["strategy"] = bundle.identity
    run = artifacts.Run(args.output, config)
    matches = []
    for index, seed in enumerate(args.seeds):
        async with lobby(args, run.path, seed) as sessions:
            await vigil_learning.ready(sessions, tuple(morning.trade(seed, i) if first_jobs is not None or rotate
                                                       else i % 6 for i in range(args.seats)))
            fingerprint = vigil_study.setup(sessions)
            worker = bundle.worker(len(sessions)) if bundle else None
            try:
                with_index = index + getattr(args, "offset", 0)
                async with asyncio.TaskGroup() as group:
                    playing = [group.create_task(play(s, args, witness=witness,
                        **(bundle.controls(with_index, i, worker) if bundle else {})))
                        for i, s in enumerate(sessions)]
            finally:
                if worker:
                    await worker.close()
            participants = [task.result() for task in playing]
        check_lobby(run.path, seed, args.seats, config.get("lobby_retries", 0))
        artifacts.save(run.path / f"private-{seed}.json", participants)
        meter = (stats.rounded(dict(usage=dict(worker.profile), latency=worker.times)) if worker else None)
        if index == 0 and startup is not None:
            meter["startup"] = stats.rounded(startup)
        morning.check_assignment(participants, seed, first_jobs)
        markets.check_assignment(participants, seed, rotate)
        visits.check_assignment(participants, config.get("conduct"))
        verdict.check_assignment(participants, config.get("endorsement"))
        council_time.check_assignment(participants, config.get("discussion_seconds"))
        supplements.check_assignment(participants, config.get("witness"), config.get("witness_profile"))
        scores = conversations.grade(participants, meter=meter)
        match = {"seed": seed, "fingerprint": fingerprint, "winner": participants[0]["summary"]["result"],
                 **scores}
        if meter is not None:
            match["meter"] = meter
        artifacts.save(run.path / f"match-{seed}.json", match)
        matches.append(match)
        print("Watch", seed, match["winner"], scores["voices"], scores["intents"], flush=True)
    report = {"study": config["study"], "config_sha256": run.config, **conversations.summary(matches)}
    run.finish(report, [sys.modules[__name__], vigil_learning, vigil_room, vigil_study, artifacts, stats,
                        conversations, skills, duties, jobs, keeper, social, social_memory, dialogue,
                        initiative, training, director, beliefs, vigil_guides, social_learning, counsel,
                        audience, partners, repair, aid, bells, care, triage, sharing, stock, morning, verdict, standby,
                        markets, rests, field_choices, alerts, warnings, recovery,
                        *([council_time] if "discussion_seconds" in config else []),
                        *([visits, meetings] if config.get("conduct") in meetings.MODES else []),
                        *([supplements, strategy, testimony] if witness else [])])
    artifacts.verify(run.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--witness", choices=supplements.MODES, help="Only with four seats and --endorsement formal")
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--lobby-retries", type=int, choices=(0, 1, 2), default=0,
                        help="Repeat only a guest SIGPIPE before initial bridge connection and before its log exists")
    parser.add_argument("--channels", choices=vigil_room.CHANNELS, required=True)
    parser.add_argument("--memory", choices=social_memory.MEMORIES, default="evidence")
    parser.add_argument("--conduct", choices=social.CONDUCT, default="standard")
    parser.add_argument("--dialogue", choices=repair.MODES)
    parser.add_argument("--trade-cycle", action="store_true",
                        help="rotate jobs and measure the first mirror offer and field controls during pauses")
    parser.add_argument("--seconds", type=int, default=285)
    parser.add_argument("--silent", action="store_true")
    parser.add_argument("--stock", action="store_true", help="Record local bandage availability for offline grading")
    parser.add_argument("--aid-window", action="store_true", help="Audit time, outcome and kit use during rescues")
    parser.add_argument("--bell-window", action="store_true", help="Audit first-day cover and readiness")
    parser.add_argument("--endorsement", choices=verdict.MODES,
                        help="Record verdicts and use informal council wording for the selected team(s)")
    parser.add_argument("--discussion-seconds", type=int, choices=(council_time.SECONDS,),
                        help="Verify the first-day authority clock and record when agents speak")
    routes = parser.add_mutually_exclusive_group()
    routes.add_argument("--locked", action="store_true", help="alias for --routes neither")
    routes.add_argument("--routes", choices=ROUTES, default="both")
    parser.add_argument("--no-bell", action="store_true")
    parser.add_argument("--guide", help=", ".join((*social_learning.MODES, *vigil_guides.TRANSFER,
                                                   *vigil_guides.LOCAL, "cached", "first_choice")) + " or a recorded probe name")
    parser.add_argument("--decisions", type=Path, help="verified offline language strategy folder")
    parser.add_argument("--fitted", type=Path, help="verified social return model")
    parser.add_argument("--local", type=Path, help="verified model directory for " + ", ".join(vigil_guides.LOCAL))
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    asyncio.run(run(parser.parse_args()))
