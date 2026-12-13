"""Account for navigation outcomes during complete, ordinary Vigil watches.

Only the local synchronous callback reads the just-queued navigation
envelope. It retains the stop bit, never a position, path or utterance.
Actual authority outcomes are matched before publishing totals.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from pathlib import Path
import sys

from actor_autonomy import director
from actor_research import artifacts, conversations, reach, stats, verdict
from actor_runtime import mailbox, session, skills
from actor_vigil import NAVIGATE, duties, initiative, jobs, keeper, pb, play, social, social_memory
import vigil_learning
import vigil_room
import vigil_social
import vigil_stops
import vigil_study


class Motion(vigil_stops.Trace):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.cleanup = {}
        self.issued = 0
        self.last = 0

    def __call__(self, phase, fields):
        key = fields.get("command_id")
        if phase == "command_queued":
            # RuntimeSession emits this event synchronously immediately after
            # put_latest. No await, no mailbox mutation and no second lease.
            self.issued += 1
            if fields["capability_id"] != NAVIGATE:
                return
            if type(key) is not int or key <= self.last or len(self.records) >= 8192:
                raise ValueError("Invalid navigation command sequence")
            envelope = self.owner.mailbox.commands[(self.owner.world.self_actor_id, NAVIGATE)].command
            message = pb.NavigateCommand()
            if envelope.command_id != key or not envelope.payload.Unpack(message):
                raise ValueError("Expected the issued navigation envelope")
            self.issue(key, message.stop)
            self.last = key
        elif phase == "skill_command" and key in self.records:
            if key in self.cleanup or type(fields["cleanup"]) is not bool:
                raise ValueError("Mismatched Skill command trace")
            self.cleanup[key] = fields["cleanup"]
        else:
            super().__call__(phase, fields)

    def ready(self):
        return not self.records or self.complete()

    def reconcile(self, sent):
        if (self.owner.trace_errors or self.error or not self.ready()
                or self.records.keys() != self.cleanup.keys()):
            raise ValueError("Incomplete owner trace")
        counts = Counter(self.counts()) if self.records else Counter()
        if self.issued != sent + counts["stop_local"] + counts["steer_local"]:
            raise ValueError("Wire and navigation counts differ")
        counts.update(issued=self.issued, sent=sent)
        next_command = next_wire = None
        for key in reversed(self.records):
            command, status = self.records[key]
            if self.cleanup[key]:
                if command != "stop":
                    raise ValueError("Cleanup tried to steer")
                counts["cleanup_" + status] += 1
            # At the bridge the first following navigation could itself
            # have been displaced inside Python before reaching the wire.
            if status in ("bridge", "local"):
                successor = next_command if status == "local" else next_wire
                if successor is None:
                    raise ValueError("Missing replacement")
                counts[command + "_" + status + "_then_" + successor] += 1
            next_command = "cleanup" if self.cleanup[key] else command
            if status != "local":
                next_wire = next_command
        return dict(counts)


async def participant(owner, args):
    if owner.trace_sink is not None or owner.trace_errors or owner.pending_commands:
        raise ValueError("Start with an idle, unobserved owner")
    trace = Motion(owner)
    sent = owner.commands_sent
    owner.trace_sink = trace
    diary = reach.Observer()
    try:
        player = await vigil_social.play(owner, args, observer=diary)
        await vigil_room.wait_until(lambda: trace.ready() and not owner.pending_commands,
                                    3, "final navigation receipts")
        return player, trace.reconcile(owner.commands_sent - sent), diary
    finally:
        owner.trace_sink = None


def verify_successors(t, statuses):
    """Check both sides of each replacement without joining individual owner logs."""
    moves, targets = ("steer", "stop"), ("steer", "stop", "cleanup")
    stages = ("local", "bridge")
    allowed = {"issued", "sent"} | {k + "_" + s for k in targets for s in statuses}
    allowed.update(f"{k}_{s}_then_{n}" for k in moves for s in stages for n in targets)
    if t.keys() - allowed or not t["issued"]:
        raise ValueError("Unknown or empty navigation receipt")
    for stage in stages:
        for kind in moves:
            if sum(t[f"{kind}_{stage}_then_{n}"] for n in targets) != t[f"{kind}_{stage}"]:
                raise ValueError("Missing or duplicate replacement count")
        # Each command has at most one immediate predecessor per stream.
        # A cleanup is a subset of stops. A wire successor cannot be local.
        # One command may succeed both a local discard and a wire replacement.
        visible = {k: sum(t[k + "_" + s] for s in statuses if stage == "local" or s != "local")
                   for k in targets}
        visible["stop"] -= visible["cleanup"]
        incoming = {n: sum(t[f"{k}_{stage}_then_{n}"] for k in moves) for n in targets}
        # A non-empty stream has a first command with no predecessor.
        size = sum(visible.values())
        if any(incoming[n] > visible[n] for n in targets) or (size and sum(incoming.values()) >= size):
            raise ValueError("Replacement needs a distinct successor in the same stream")


def verify_blocks(config, report):
    enriched = config["study"] == "vigil.motion.v2"
    if (not enriched and config["study"] != "vigil.motion.v1"
            or [g["seed"] for g in report["games"]] != config["seeds"]
            or len(set(config["seeds"])) != len(config["seeds"])):
        raise ValueError("Unexpected motion profile or seeds")
    total = Counter()
    statuses = ("accepted", "local", "bridge", "other")
    for g in report["games"]:
        t = Counter(g["commands"])
        if (any(type(n) is not int or n < 1 for n in t.values())
                or t["issued"] != t["sent"] + t["steer_local"] + t["stop_local"]
                or sum(t[f"{kind}_{s}"] for s in statuses for kind in ("steer", "stop")) > t["issued"]
                or any(t["cleanup_" + s] > t["stop_" + s] for s in statuses)):
            raise ValueError("Inconsistent issued or cleanup counts")
        verify_successors(t, statuses)
        total.update(t)
        scores = g["scores"]
        if (any(type(n) is not int or n < 0 for n in scores.values())
                or sum(scores["ending_" + e] for e in verdict.WINNER) != 1
                or sum(scores["ending_" + e] for e, w in verdict.WINNER.items() if w == "village")
                != scores["village_wins"]):
            raise ValueError("Expected a single compatible terminal reason")
        if enriched:
            reach.check(g["care"])
    if report["commands"] != dict(total):
        raise ValueError("Motion totals differ from the sum of games")


async def run(args):
    if (not 1 <= len(args.seeds) <= 8 or len(set(args.seeds)) != len(args.seeds)
            or any(not 0 <= seed < 2**31 for seed in args.seeds)):
        raise ValueError("Use one to eight distinct game seeds")
    options = argparse.Namespace(endorsement=args.endorsement, seconds=285, memory="evidence",
                                 silent=False, no_bell=False, locked=False)
    config = dict(study="vigil.motion.v2", seats=args.seats, seeds=args.seeds,
                  channels="personal", build=vigil_study.identify(args.player), **vars(options))
    output = artifacts.Run(args.output, config)
    games = []
    for seed in args.seeds:
        async with vigil_room.room(args.player, output.path / f"room-{seed}", seats=args.seats,
                                   seed=seed, channels="personal") as owners:
            await vigil_learning.ready(owners, tuple(i % 6 for i in range(args.seats)))
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(participant(owner, options)) for owner in owners]
            people, observed, diaries = zip(*(t.result() for t in tasks), strict=True)
            verdict.check_assignment(people, args.endorsement)
            counts = conversations.grade(people)["counts"]
            results = sum((Counter(t) for t in observed), Counter())
            members = {p["ref"] for p in people}
            aid = sum((d.counts(members) for p, d in zip(people, diaries, strict=True)
                       if p["summary"]["role"] == "villager"), Counter())
            reach.check(aid)
        measures = ("confirmed", "interruptions", "village_wins", "lines", "civilian_survivors")
        games.append(dict(seed=seed, commands=dict(results), care=stats.rounded(dict(aid)),
                          scores={k: counts.get(k, 0) for k in (*measures, *verdict.METRICS)}))
        print("Verified", seed, dict(results), flush=True)
    total = dict(sum((Counter(g["commands"]) for g in games), Counter()))
    report = dict(config_sha256=output.config, games=games, commands=total)
    verify_blocks(config, report)
    output.finish(report,
        [sys.modules[__name__], vigil_room, vigil_stops, vigil_learning, vigil_study, vigil_social,
         duties, initiative, jobs, keeper, play, social, social_memory, director, mailbox, session,
         skills, artifacts, conversations, verdict, reach, stats])
    artifacts.verify(output.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--endorsement", choices=verdict.MODES, default="formal")
    asyncio.run(run(parser.parse_args()))
