"""Measure the Skill's wait for a superseded, expired or acknowledged command offline."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from importlib.resources import files
import json
import math
from pathlib import Path
import statistics
import sys
import time

from actor.core.v1 import actor_pb2 as core, bridge_pb2 as wire
from actor_research import artifacts
from actor_runtime import extensions, mailbox, session, skills
from actor_standard import LOCOMOTION, Locomotion2DCommand

CASES = ("ack", "supersede", "expired")
WAIT = .02
REPEATS = 64
BURST = 1000


class Empty(skills.SkillModel):
    pass


async def connect():
    owner = session.RuntimeSession(extensions.ExtensionRegistry.discover())
    identity = dict(game_id="queue", game_version="1.0.0", self_actor_id="one",
                    protocol_version=core.ProtocolVersion(major=1))
    doc = json.loads(files("actor.metadata").joinpath("standard.v1.json").read_bytes())
    manifest = core.CapabilityManifest(**identity)
    manifest.extensions.add(**{k: doc[k] for k in ("extension_id", "extension_version",
        "supported_protocol_major", "schema_hash")}, required=True)
    for entry in doc["capabilities"]:
        entry["kind"] = {"observation": 1, "command": 2, "event": 3}[entry["kind"]]
        entry["command_delivery"] = {"latest": 2, "ordered": 1}.get(entry.get("command_delivery"), 0)
        manifest.capabilities.add(**entry)
    await owner.accept(wire.GameToRuntime(session_id="one", sequence=1, hello=core.GameHello(**identity)))
    await owner.accept(wire.GameToRuntime(session_id="one", sequence=2, manifest=manifest))
    return owner


class Probe(skills.ActorSkill):
    def __init__(self, owner):
        self.owner = owner

    async def cleanup(self, ctx):
        pass  # The loopback receiver has no running movement to stop.

    async def execute(self, ctx, args):
        key = ctx.command(LOCOMOTION, Locomotion2DCommand(desired_move_x=1))
        self.expected = key
        if self.mode == "expired":
            # Reproduce an aged mailbox without depending on OS sleep accuracy.
            pending = next(iter(self.owner.mailbox.commands.values())).command
            pending.issued_at_unix_ms -= 1_000
            self.expected = None
        elif self.mode == "supersede":
            self.expected = ctx.command(LOCOMOTION, Locomotion2DCommand())
        started = time.perf_counter_ns()
        try:
            answer = await ctx.wait_command(key, timeout_seconds=WAIT)
            if answer.command_id != key:
                raise ValueError("Received another command's reply")
            self.reason = answer.error.code or core.CommandStatus.Name(answer.status)
        finally:
            self.elapsed = (time.perf_counter_ns() - started) / 1e6
        return Empty()


def stats(values):
    return dict(median=round(statistics.median(values), 4),
                p95=round(sorted(values)[math.ceil(.95 * len(values)) - 1], 4))


async def main(output):
    run = artifacts.Run(output, dict(study="actor.dispatch.v1", cases=CASES,
        deadline_ms=WAIT * 1000, repeats=REPEATS, burst=BURST))
    owner = await connect()
    probe = Probe(owner)
    registry = skills.SkillRegistry()
    registry.register(skills.SkillDefinition("queue.probe", "1.0.0", "Measure dispatch",
        Empty, Empty, lambda: probe, (skills.CapabilityRequirement(LOCOMOTION, Locomotion2DCommand,
        "command"),), (LOCOMOTION,), timeout_seconds=2))
    engine = skills.SkillScheduler(owner, registry)
    received = []

    async def drain():
        async for packet in owner.outgoing():
            if packet.HasField("command"):
                received.append(packet.command.command_id)
                await owner.accept(wire.GameToRuntime(session_id="one", sequence=owner.last_received_sequence + 1,
                    command_result=core.CommandResult(command_id=received[-1], status=core.COMMAND_STATUS_ACCEPTED)))

    writer = asyncio.create_task(drain())
    durations = {mode: [] for mode in CASES}
    outcomes = {mode: Counter() for mode in CASES}
    try:
        for _ in range(REPEATS):
            for mode in CASES:
                received.clear()
                probe.mode = mode
                result = await engine.run("queue.probe", {})
                if result.status == "timed_out" and result.reason == "command_timeout":
                    outcomes[mode]["command_timeout"] += 1
                elif result.status == "succeeded":
                    outcomes[mode][probe.reason] += 1
                else:
                    raise ValueError((result.status, result.reason))
                if received != ([] if probe.expected is None else [probe.expected]):
                    raise ValueError(f"Wrong command dispatched in {mode}")
                durations[mode].append(probe.elapsed)
    finally:
        owner.close()
        await writer

    producer = await connect()
    bursts = []
    try:
        sample = Locomotion2DCommand()
        for _ in range(REPEATS):
            start = time.perf_counter_ns()
            for _ in range(BURST):
                producer.command(LOCOMOTION, sample)
            bursts.append((time.perf_counter_ns() - start) / 1e6)
        if len(producer.mailbox.commands) != 1 or producer.mailbox.replaced != REPEATS * BURST - 1:
            raise ValueError("Burst exceeded latest-value capacity")
    finally:
        producer.close()
    report = dict(config_sha256=run.config, sent=owner.commands_sent, samples=len(owner.command_result_rtt_ms),
                  outcomes=outcomes, burst_ms=stats(bursts), wait_ms={k: stats(v) for k, v in durations.items()})
    run.finish(report, [sys.modules[__name__], session, mailbox, skills, extensions, artifacts],
               timing=dict(wait_ms=durations, burst_ms=bursts))
    artifacts.verify(output)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(main(parser.parse_args().output))
