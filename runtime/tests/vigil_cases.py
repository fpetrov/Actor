"""A guest connection over real extension negotiation. No authority data."""
from importlib import resources
import json

from actor.core.v1 import actor_pb2 as core
from actor_runtime.session import RuntimeSession
from actor_vigil import COUNCIL, NEARBY, WATCH, WORK, pb
from conftest import envelope, message, negotiate


async def connection(registry):
    manifest = core.CapabilityManifest(game_id="vigil", game_version="0.14.0",
        self_actor_id="actor-1", protocol_version=core.ProtocolVersion(major=1))
    doc = json.loads(resources.files("extensions.vigil.metadata").joinpath("vigil.v1.json").read_bytes())
    manifest.extensions.add(extension_id="vigil", required=True, extension_version=doc["extension_version"],
                            supported_protocol_major=1, schema_hash=doc["schema_hash"])
    for row in doc["capabilities"]:
        row["kind"] = {"observation": 1, "command": 2, "event": 3}[row["kind"]]
        row["command_delivery"] = {"latest": 2, "ordered": 1}.get(row.get("command_delivery"), 0)
        manifest.capabilities.add(**row)
    session = RuntimeSession(registry)
    await negotiate(session, manifest)
    return session


async def observe(session, phase="day", *, owner="actor-1", work=None, nearby=None, council=None,
                  revision=None, round=1, day=1, **overrides):
    seq = session.last_received_sequence + 1
    stamp = pb.Stamp(round=round, day=day, phase=phase, revision=seq if revision is None else revision)
    state = {"role": "villager", "position": pb.Point(x=100, y=100), "can_move": phase == "day",
             "coins": 3, "players": 3, "available": []}
    state.update(overrides)
    payloads = ((WATCH, pb.WatchObservation(stamp=stamp, **state)),
                (WORK, pb.WorkObservation(stamp=stamp, **(work or {}))),
                (NEARBY, pb.NearbyObservation(stamp=stamp, **(nearby or {}))),
                (COUNCIL, pb.CouncilObservation(stamp=stamp, **(council or {}))))
    await session.accept(message(seq, observation=core.ObservationFrame(revision=seq, observations=[
        envelope(cap, "vigil", value, entity=owner) for cap, value in payloads])))
    return stamp


async def acknowledge(session, status=core.COMMAND_STATUS_ACCEPTED, *, code=""):
    async for outgoing in session.outgoing():
        if outgoing.HasField("command"):
            break
    cmd = outgoing.command
    receipt = core.CommandResult(command_id=cmd.command_id, status=status)
    if code:
        receipt.error.code = code
    await session.accept(message(session.last_received_sequence + 1, command_result=receipt))
    payload = {"vigil.act": pb.ActionCommand, "vigil.navigate": pb.NavigateCommand,
               "vigil.voice": pb.VoiceCommand}[cmd.capability_id]()
    assert cmd.payload.Unpack(payload)
    return payload
