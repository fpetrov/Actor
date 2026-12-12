"""Measure rotation after a bounded objective on a quiet or moving clock."""
from __future__ import annotations

import argparse
import asyncio
import math
from pathlib import Path
import statistics
import sys
import time

from actor.core.v1 import actor_pb2 as core, bridge_pb2 as wire
from actor_research import artifacts
from actor_runtime import brains, builtin_skills, episodes, objectives, session, skills
from actor_runtime.extensions import ExtensionRegistry

TESTS = [(ms, hz, 4 if ms == 2000 else 20) for ms in (20, 150, 2000) for hz in (0, 10)]


class Clock:
    def __init__(self, expected):
        self.started, self.closed, self.expected = [], [], expected

    def evaluate(self, owner):
        state = "terminal" if len(self.closed) >= self.expected else "active"
        return episodes.EpisodeDirective(state=state, scope_id="game", episode_key="single")

    def factory(self):
        clock = self

        class Timed(brains.SequenceBrain):
            async def start(self, objective, catalog):
                if len(clock.closed) != len(clock.started):
                    raise ValueError("Previous provider still executing")
                clock.started.append(time.monotonic())
                await super().start(objective, catalog)

            async def close(self):
                await super().close()
                clock.closed.append(time.monotonic())

        return Timed([brains.SkillCall(skill_id="actor.wait", arguments={"duration_seconds": .015}),
                      brains.FinishObjective(status="success")])


async def run_case(cooldown_ms, hz, count):
    """Each transition is measured from close() until the next start()."""
    clock = Clock(count + 1)
    owner = session.RuntimeSession(ExtensionRegistry())
    registry = skills.SkillRegistry()
    for spec in builtin_skills.skill_package():
        registry.register(spec)
    hello = dict(game_id="clock", game_version="1.0.0", self_actor_id="seat",
                 protocol_version=core.ProtocolVersion(major=1))

    async def send(**body):
        await owner.accept(wire.GameToRuntime(session_id="clock", sequence=owner.last_received_sequence + 1,
                                             **body))

    async def frames():
        while True:
            await asyncio.sleep(1 / hz)
            await send(observation=core.ObservationFrame(revision=owner.last_received_sequence + 1))

    pulse = None
    try:
        await send(hello=core.GameHello(**hello))
        await send(manifest=core.CapabilityManifest(**hello))
        ctl = episodes.MatchEpisodeController(owner, registry, clock.factory, clock,
            limits=episodes.EpisodeLimits(duration_seconds=45, restart_cooldown_seconds=cooldown_ms / 1000))
        if hz:
            pulse = asyncio.create_task(frames())
        end = await ctl.run()
        if (end.status != "completed" or not end.authoritative_terminal or end.episodes != count + 1
                or end.decisions != 2 * end.episodes or len(clock.started) != len(clock.closed)
                or len(clock.closed) != end.episodes):
            raise ValueError(f"Invalid run {end.status} {end.reason} with {end.episodes} episodes")
        samples = [(start - close) * 1000 - cooldown_ms
                   for start, close in zip(clock.started[1:], clock.closed[:-1], strict=True)]
        if min(samples) < 0 or hz and owner.observation_frames == 0:
            raise ValueError("Skipped required delay or lost the active clock")
        return samples, owner.observation_frames, ctl.report().get("activity")
    finally:
        owner.close()
        if pulse is not None:
            pulse.cancel()
            try:
                await pulse
            except asyncio.CancelledError:
                pass


async def main(output):
    run = artifacts.Run(output, dict(study="actor.rotation.v1", scenarios=TESTS, wait_ms=15))
    stats, traces = [], []
    for cooldown, hz, n in TESTS:
        extra, frames, activity = await run_case(cooldown, hz, n)
        row = dict(required_ms=cooldown, hz=hz, transitions=n, frames=frames,
                   median_ms=round(statistics.median(extra), 3),
                   p95_ms=round(sorted(extra)[math.ceil(.95 * n) - 1], 3),
                   max_ms=round(max(extra), 3))
        print(row, flush=True)
        stats.append(row)
        traces.append(dict(extra_ms=extra, activity=activity))
    run.finish(dict(config_sha256=run.config, stats=stats), [sys.modules[__name__], session, episodes,
               brains, builtin_skills, objectives, skills, artifacts], timing=traces)
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    asyncio.run(main(parser.parse_args().output))
