"""Synthetic stale-dispatch race through a negotiated session and the real Vigil director.

Run as a script against either installed runtime. No Unity, world internals or model.
"""
import asyncio
import json
import statistics
import time

from actor.core.v1 import actor_pb2 as core
from actor_runtime.extensions import ExtensionRegistry
from actor_vigil import ACT, NAVIGATE, duties, pb
from conftest import message
from vigil_cases import connection, observe


async def watch(registry, delay_ms):
    guest = await connection(registry)
    day = dict(clock=.6, works=2, revision=12, work={"belfry": {"x": 400, "y": 100},
                                                        "shop": {"x": 600, "y": 100}})
    await observe(guest, **day)
    rejected, voted = asyncio.Event(), asyncio.Event()
    stamps, stops, ballots = [], [], []
    opened = 0.

    async def advance():
        nonlocal opened
        await rejected.wait()
        if delay_ms:
            # The stream can advance without a fresh authority revision.
            await asyncio.sleep(delay_ms / 2000)
            await observe(guest, **day)
            await asyncio.sleep(delay_ms / 2000)
        opened = time.monotonic()
        await observe(guest, "voting", revision=13, council={"self": 1}, available=[pb.ACTION_KIND_VOTE])

    async def bridge():
        async for packet in guest.outgoing():
            if not packet.HasField("command"):
                continue
            cmd = packet.command
            reply = core.CommandResult(command_id=cmd.command_id, status=core.COMMAND_STATUS_ACCEPTED)
            if cmd.capability_id == NAVIGATE:
                move = pb.NavigateCommand()
                assert cmd.payload.Unpack(move)
                if move.stop:
                    stops.append(time.monotonic())
                else:
                    stamps.append(move.expected.revision)
                    reply.status = core.COMMAND_STATUS_REJECTED
                    reply.error.code = "WatchChanged"
                    rejected.set()
            else:
                action = pb.ActionCommand()
                assert cmd.capability_id == ACT and cmd.payload.Unpack(action)
                assert action.kind == pb.ACTION_KIND_VOTE and action.expected.revision == 13 and opened
                ballots.append((time.monotonic() - opened) * 1000)
            await guest.accept(message(guest.last_received_sequence + 1, command_result=reply))
            if ballots:
                await observe(guest, "voting", revision=14, council={"self": 1, "voted": True})
                await voted.wait()
                await observe(guest, "ended", result="village", revision=15)
                return

    def record(decision):
        if decision.result.confirmed:
            voted.set()

    try:
        async with asyncio.timeout(3), asyncio.TaskGroup() as group:
            group.create_task(advance())
            group.create_task(bridge())
            activity = await duties.director(guest, convene=True, record=record).run(seconds=2., limit=4)
        assert activity.confirmed == 1 and activity.reason == "terminated"
        assert stamps and set(stamps) == {12} and len(stops) == len(stamps) and len(ballots) == 1
        return len(stamps) - 1, stops[0] < opened, ballots[0]
    finally:
        guest.close()


async def main():
    registry = ExtensionRegistry.discover()
    for delay in (0, 25, 80, 200):
        runs = [await watch(registry, delay) for _ in range(8)]
        print(json.dumps(dict(update_ms=delay, votes=len(runs), extra_moves=sum(r[0] for r in runs),
                              stopped_before_update=sum(r[1] for r in runs),
                              median_vote_ms=round(statistics.median(r[2] for r in runs), 3))))


if __name__ == "__main__":
    asyncio.run(main())
