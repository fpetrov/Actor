"""Game side of a bounded, sequential Actor Core v1 session for Python simulators.

One seat, one input lane. A controller sends one intent and waits for readback.
Both callbacks run synchronously in the simulator's event loop. A real-time
engine with separate render and network threads needs its own frame pump.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import inspect
import json
import math
import re
import secrets
import time

from google.protobuf.message import Message
import grpc

from actor.core.v1 import actor_pb2 as core, bridge_pb2 as wire, bridge_pb2_grpc as rpc
from .errors import ActorError
from .extensions import ExtensionRegistry, type_url


@dataclass(frozen=True)
class TurnReport:
    accepted: int
    rejected: int
    expired: int
    observations: int


def turn_manifest(*, game_id: str, game_version: str, actor_id: str, documents: Iterable[bytes],
                  capabilities: Iterable[str]) -> core.CapabilityManifest:
    """Project generated extension metadata onto the actions and sensors implemented here."""
    requested = set(capabilities)
    result = core.CapabilityManifest(game_id=game_id, game_version=game_version, self_actor_id=actor_id,
                                     protocol_version=core.ProtocolVersion(major=1))
    for document in documents:
        spec = json.loads(document)
        selected = [item for item in spec["capabilities"] if item["capability_id"] in requested]
        if not selected:
            continue
        result.extensions.add(extension_id=spec["extension_id"], extension_version=spec["extension_version"],
                              supported_protocol_major=spec["supported_protocol_major"],
                              schema_hash=spec["schema_hash"], required=True)
        for raw in selected:
            if raw["extension_id"] != spec["extension_id"] or raw["kind"] not in ("observation", "command"):
                raise ValueError("Expected a declared sensor or command in its own extension")
            item = dict(raw)
            item["kind"] = {"observation": core.CAPABILITY_KIND_OBSERVATION,
                            "command": core.CAPABILITY_KIND_COMMAND}[raw["kind"]]
            if "command_delivery" in item:
                item["command_delivery"] = {"ordered": core.COMMAND_DELIVERY_ORDERED,
                                            "latest": core.COMMAND_DELIVERY_LATEST}[item["command_delivery"]]
            result.capabilities.add(**item)
    if requested != {c.capability_id for c in result.capabilities}:
        raise ValueError("Missing capability in generated metadata")
    return result


class _Turns:
    """One run's dispatch state. Never share a command watermark between sessions."""

    def __init__(self, manifest, registry):
        self.manifest = core.CapabilityManifest()
        self.manifest.CopyFrom(manifest)
        m = self.manifest
        if (not m.self_actor_id or not m.game_id or not m.game_version or m.protocol_version.major != 1
                or not 1 <= len(m.extensions) <= 32 or not 2 <= len(m.capabilities) <= 128
                or not all(ext.required for ext in m.extensions)):
            raise ValueError("Expected a bounded v1 manifest with required, typed extensions")
        registry.negotiate(m.extensions)
        self.versions = {ext.extension_id: ext.extension_version for ext in m.extensions}
        self.sensors = {}
        self.command = None
        seen = set()
        for c in m.capabilities:
            if c.extension_id not in self.versions or not c.capability_id or c.capability_id in seen:
                raise ValueError("Invalid turn capability")
            seen.add(c.capability_id)
            if c.kind == core.CAPABILITY_KIND_OBSERVATION:
                url = c.output_type_url
                self.sensors[c.capability_id] = c
            elif c.kind == core.CAPABILITY_KIND_COMMAND and self.command is None:
                url = c.input_type_url
                self.command = c
            else:
                raise ValueError("Turn games need a single command lane and only observations")
            if registry.resolve_type(url) is None or not registry.package_has_type(c.extension_id, url):
                raise ValueError("Turn payload differs from its declared extension")
        if self.command is None:
            raise ValueError("Missing turn command")
        self.registry = registry
        self.last_id = 0
        self.revision = 0

    def frame(self, values):
        if inspect.iscoroutine(values):
            values.close()
        if not isinstance(values, Mapping) or values.keys() != self.sensors.keys():
            raise ValueError("Return exactly the advertised observations for this seat")
        frame = core.ObservationFrame(revision=self.revision + 1)
        for name, sensor in self.sensors.items():
            payload = values[name]
            if not isinstance(payload, Message) or type_url(type(payload)) != sensor.output_type_url:
                raise ValueError("Incorrect observation payload")
            envelope = frame.observations.add(capability_id=name, entity_id=self.manifest.self_actor_id,
                extension_id=sensor.extension_id, extension_version=self.versions[sensor.extension_id])
            envelope.payload.Pack(payload)
        self.revision += 1
        return frame

    def dispatch(self, command, step):
        expected = self.command
        if command.command_id <= self.last_id:
            raise ActorError("CommandOrderInvalid", "Expected a new command ID on the input lane")
        self.last_id = command.command_id

        def reject(code, status=core.COMMAND_STATUS_REJECTED):
            return core.CommandResult(command_id=command.command_id, status=status,
                error=core.ProtocolError(command_id=command.command_id, code=code))

        if (command.target_actor_id != self.manifest.self_actor_id
                or command.capability_id != expected.capability_id or command.extension_id != expected.extension_id
                or command.extension_version != self.versions[expected.extension_id]
                or command.payload.type_url != expected.input_type_url):
            return reject("CommandContractMismatch")
        try:
            value = self.registry.decode(command.payload)
        except ActorError:
            return reject("PayloadInvalid")
        # Check expiry at the point of use, after decoding and without an intervening await.
        age = time.time_ns() // 1_000_000 - command.issued_at_unix_ms
        if not (0 <= age < command.ttl_ms <= 5000):
            return reject("CommandExpired", core.COMMAND_STATUS_TIMED_OUT)
        accepted = step(value)
        if inspect.iscoroutine(accepted):
            accepted.close()
        if type(accepted) is not bool:
            raise TypeError("The simulator step must return a synchronous bool")
        if not accepted:
            return reject("CommandDeclined")
        return core.CommandResult(command_id=command.command_id, status=core.COMMAND_STATUS_ACCEPTED)


async def play_turns(manifest: core.CapabilityManifest, registry: ExtensionRegistry, *,
                     endpoint: str, token: str, observe: Callable[[], Mapping[str, Message]],
                     step: Callable[[Message], bool], max_commands: int = 256, seconds: float = 60) -> TurnReport:
    """Run through explicit Runtime disconnect. Only the game's state can establish the outcome."""
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", endpoint)
    if not match or not 1 <= int(match[1]) <= 65535:
        raise ValueError("Expected the launcher's IPv4 loopback endpoint")
    if not 32 <= len(token) <= 1024 or not token.isascii() or not token.isprintable():
        raise ValueError("Invalid local bridge credential")
    if (type(max_commands) is not int or not 1 <= max_commands <= 1_000_000
            or type(seconds) not in (int, float) or not 0 < seconds <= 14400 or not math.isfinite(seconds)):
        raise ValueError("Expected finite session limits")
    if any(not callable(fn) or inspect.iscoroutinefunction(fn) for fn in (observe, step)):
        raise TypeError("Turn callbacks must be synchronous")
    turns = _Turns(manifest, registry)
    m = turns.manifest
    session = secrets.token_hex(16)
    sent = received = accepted = rejected = expired = 0

    async def send(**body):
        nonlocal sent
        sent += 1
        await call.write(wire.GameToRuntime(session_id=session, sequence=sent, **body))

    async def receive():
        nonlocal received
        packet = await call.read()
        if packet is grpc.aio.EOF:
            raise ActorError("UnexpectedClose", "Runtime stream ended without Disconnect")
        if packet.session_id != session or packet.sequence != received + 1:
            raise ActorError("StreamOrderInvalid", "Wrong session or sequence from Runtime")
        received += 1
        if packet.HasField("error"):
            raise ActorError("RuntimeError", "Runtime reported a protocol error")
        return packet

    options = (("grpc.enable_http_proxy", 0), ("grpc.max_send_message_length", 1 << 20),
               ("grpc.max_receive_message_length", 1 << 20))
    async with asyncio.timeout(seconds), grpc.aio.insecure_channel(f"127.0.0.1:{match[1]}", options=options) as channel:
        call = rpc.ActorBridgeStub(channel).Connect(metadata=(
            ("x-actor-bridge-token", token), ("x-actor-early-headers", "1")))
        try:
            # A write racing trailers-only rejection can obscure the actual
            # status in grpc.aio. Older servers wait for the manifest before
            # sending headers, so bound this optional wait inside the budget.
            await call.wait_for_connection()
            try:
                async with asyncio.timeout(min(.2, seconds / 4)):
                    await call.initial_metadata()
            except TimeoutError:
                pass
            if call.done():
                await receive()
                raise ActorError("UnexpectedClose", "Runtime closed before GameHello")
            await send(hello=core.GameHello(game_id=m.game_id, game_version=m.game_version,
                                            self_actor_id=m.self_actor_id, protocol_version=m.protocol_version))
            await send(manifest=m)
            hello = (await receive()).hello
            if not hello.accepted or hello.protocol_version.major != 1:
                raise ActorError("HandshakeInvalid", "Runtime did not accept the turn game")
            await send(observation=turns.frame(observe()))
            while True:
                packet = await receive()
                if packet.HasField("disconnect"):
                    return TurnReport(accepted, rejected, expired, turns.revision)
                if packet.HasField("heartbeat"):
                    await send(heartbeat=core.Heartbeat(last_received_sequence=received))
                    continue
                if not packet.HasField("command"):
                    raise ActorError("StreamBodyInvalid", "Expected a command, heartbeat or disconnect")
                if accepted + rejected + expired >= max_commands:
                    raise ActorError("CommandLimitExceeded", "Turn command budget reached")
                receipt = turns.dispatch(packet.command, step)
                await send(command_result=receipt)
                if receipt.status == core.COMMAND_STATUS_ACCEPTED:
                    accepted += 1
                    await send(observation=turns.frame(observe()))
                elif receipt.status == core.COMMAND_STATUS_TIMED_OUT:
                    expired += 1
                else:
                    rejected += 1
        finally:
            call.cancel()
