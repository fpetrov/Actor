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
from actor_research import artifacts, conversations, verdict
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
    try:
        player = await vigil_social.play(owner, args)
        await vigil_room.wait_until(lambda: trace.ready() and not owner.pending_commands,
                                    3, "final navigation receipts")
        return player, trace.reconcile(owner.commands_sent - sent)
    finally:
        owner.trace_sink = None


async def run(args):
    if (not 1 <= len(args.seeds) <= 8 or len(set(args.seeds)) != len(args.seeds)
            or any(not 0 <= seed < 2**31 for seed in args.seeds)):
        raise ValueError("Use one to eight distinct game seeds")
    options = argparse.Namespace(endorsement=args.endorsement, seconds=285, memory="evidence",
                                 silent=False, no_bell=False, locked=False)
    output = artifacts.Run(args.output, dict(study="vigil.motion.v1", seats=args.seats, seeds=args.seeds,
                           channels="personal", build=vigil_study.identify(args.player), **vars(options)))
    games = []
    for seed in args.seeds:
        async with vigil_room.room(args.player, output.path / f"room-{seed}", seats=args.seats,
                                   seed=seed, channels="personal") as owners:
            await vigil_learning.ready(owners, tuple(i % 6 for i in range(args.seats)))
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(participant(owner, options)) for owner in owners]
            people, observed = zip(*(t.result() for t in tasks), strict=True)
            verdict.check_assignment(people, args.endorsement)
            counts = conversations.grade(people)["counts"]
            results = sum((Counter(t) for t in observed), Counter())
        measures = ("confirmed", "interruptions", "village_wins", "lines", "civilian_survivors")
        games.append(dict(seed=seed, commands=dict(results),
                          scores={k: counts.get(k, 0) for k in (*measures, *verdict.METRICS)}))
        print("Verified", seed, dict(results), flush=True)
    total = dict(sum((Counter(g["commands"]) for g in games), Counter()))
    output.finish(dict(config_sha256=output.config, games=games, commands=total),
        [sys.modules[__name__], vigil_room, vigil_stops, vigil_learning, vigil_study, vigil_social,
         duties, initiative, jobs, keeper, play, social, social_memory, director, mailbox, session,
         skills, artifacts, conversations, verdict])
    artifacts.verify(output.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--endorsement", choices=verdict.MODES, default="formal")
    asyncio.run(run(parser.parse_args()))
