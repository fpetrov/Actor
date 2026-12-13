"""The simulator peer uses the production gRPC server and generated Standard extension."""
import asyncio
from importlib import resources
import json
import time

import grpc
import pytest

from actor.core.v1 import actor_pb2 as core
from actor_runtime.errors import ActorError
from actor_runtime.extensions import ExtensionRegistry
from actor_runtime.server import RuntimeServer
from actor_runtime.turns import _Turns, TurnReport, play_turns, turn_manifest
from actor_standard import (LOCOMOTION, TRANSFORM, MOTION, Locomotion2DCommand, Transform2DObservation,
                            extension_package)

TOKEN = "in-memory-test-credential-for-turns"


def manifest(*names, source=None):
    raw = resources.files("actor.metadata").joinpath("standard.v1.json").read_bytes()
    return turn_manifest(game_id="steps", game_version="2", actor_id="south", documents=[source or raw],
                         capabilities=names or (TRANSFORM, LOCOMOTION))


@pytest.fixture
def standard():
    registry = ExtensionRegistry()
    registry.register(extension_package())
    return registry


class Simulator:
    x = 0

    def observe(self):
        return {TRANSFORM: Transform2DObservation(x=self.x)}

    def step(self, payload):
        if payload.desired_move_x != 1:
            return False
        self.x += 1
        return True


def command(number=1, **values):
    packet = core.CommandEnvelope(**({"command_id": number, "target_actor_id": "south",
        "extension_id": "actor.standard", "extension_version": extension_package().version,
        "capability_id": LOCOMOTION, "ttl_ms": 5000, "issued_at_unix_ms": time.time_ns() // 1_000_000} | values))
    packet.payload.Pack(Locomotion2DCommand(desired_move_x=1))
    return packet


def test_manifest_only_exposes_implemented_inputs_and_freezes_identity(standard):
    original = manifest()
    turns = _Turns(original, standard)
    original.self_actor_id = "north"
    assert {item.capability_id for item in original.capabilities} == {LOCOMOTION, TRANSFORM}
    assert turns.command.command_delivery == core.COMMAND_DELIVERY_LATEST
    sim = Simulator()
    assert turns.frame(sim.observe()).observations[0].entity_id == "south"
    assert turns.dispatch(command(), sim.step).status == core.COMMAND_STATUS_ACCEPTED
    with pytest.raises(ActorError, match="CommandOrderInvalid"):
        turns.dispatch(command(), sim.step)
    assert sim.x == 1


def test_manifest_requires_one_command_own_types_and_no_opaque_dependencies(standard):
    with pytest.raises(ValueError):
        manifest("missing")
    with pytest.raises(ValueError):
        _Turns(manifest(TRANSFORM, MOTION), standard)
    current = manifest()
    current.extensions[0].required = False
    with pytest.raises(ValueError):
        _Turns(current, standard)
    current = manifest()
    current.extensions[0].schema_hash = "0" * 64
    with pytest.raises(ActorError, match="SchemaHashMismatch"):
        _Turns(current, standard)
    current = manifest()
    current.capabilities.add().CopyFrom(current.capabilities[0])
    with pytest.raises(ValueError):
        _Turns(current, standard)
    current = manifest()
    current.capabilities[0].output_type_url = "type.googleapis.com/unrelated.Value"
    with pytest.raises(ValueError):
        _Turns(current, standard)
    doc = json.loads(resources.files("actor.metadata").joinpath("standard.v1.json").read_bytes())
    doc["capabilities"][0]["extension_id"] = "foreign"
    with pytest.raises(ValueError):
        manifest(source=json.dumps(doc).encode())


@pytest.mark.parametrize("change", [
    {"extension_version": "1.1"}, {"extension_id": "foreign"}, {"target_actor_id": "north"},
    {"capability_id": TRANSFORM}, {"issued_at_unix_ms": 0}, {"issued_at_unix_ms": 2 ** 60},
    {"ttl_ms": 5001}, {"ttl_ms": 0}, {"kind": "invalid"}, {"kind": "incorrect"},
])
def test_no_action_on_invalid_or_expired_command(standard, change):
    kind = change.get("kind")
    packet = command() if kind else command(**change)
    if kind == "invalid":
        packet.payload.value = b"\xff"
    elif kind == "incorrect":
        packet.payload.Pack(Transform2DObservation())
    simulator = Simulator()
    result = _Turns(manifest(), standard).dispatch(packet, simulator.step)
    assert result.status == (core.COMMAND_STATUS_TIMED_OUT if {"ttl_ms", "issued_at_unix_ms"} & change.keys()
                             else core.COMMAND_STATUS_REJECTED)
    assert simulator.x == 0 and result.command_id == result.error.command_id == 1


def test_strict_projection_and_callbacks(standard):
    turns = _Turns(manifest(), standard)
    obs = Simulator().observe()
    for invalid in ({}, obs | {MOTION: None}, {TRANSFORM: Locomotion2DCommand()}, None):
        with pytest.raises(ValueError):
            turns.frame(invalid)
    assert turns.revision == 0
    with pytest.raises(TypeError):
        turns.dispatch(command(), lambda payload: 1)


@pytest.mark.parametrize("bad", [
    "http://127.0.0.1:10@outside.invalid", "http://0.0.0.0:8888", "http://127.0.0.1:65536",
    "http://127.0.0.1:0", "http://127.0.0.1:5555/anything", "https://localhost:8080",
])
async def test_reject_non_launcher_endpoints_before_callbacks(standard, bad):
    awaitable = play_turns(manifest(), standard, endpoint=bad, token=TOKEN, step=pytest.fail, observe=pytest.fail)
    with pytest.raises(ValueError):
        await awaitable


@pytest.fixture
async def server(standard):
    srv = RuntimeServer(standard, TOKEN, port=0, command_timeout_ms=1500)
    await srv.start()
    try:
        yield srv
    finally:
        await srv.stop()


def run(server, sim, **options):
    return play_turns(manifest(), server.registry, observe=sim.observe, step=sim.step,
                      **({"endpoint": f"http://127.0.0.1:{server.port}", "token": TOKEN, "seconds": 8} | options))


async def connect(server, sim, **options):
    task = asyncio.create_task(run(server, sim, **options))
    session = await server.next_session(timeout=3)
    await session.world.wait_until(lambda world: world.revision == 1, timeout=3)
    return task, session


async def test_negotiated_live_server_step_receipt_readback_and_fresh_session(server):
    seen = set()
    for _ in range(2):
        sim = Simulator()
        task, session = await connect(server, sim)
        assert not session.world.inboxes  # No game events were negotiated here.
        assert session.session_id not in seen and session.world.latest(Transform2DObservation).x == 0
        seen.add(session.session_id)
        for value in (1, -1, 1):
            number = session.command(LOCOMOTION, Locomotion2DCommand(desired_move_x=value))
            receipt = await asyncio.wait_for(session._wait_receipt(number), timeout=3)
            assert receipt.status == (core.COMMAND_STATUS_ACCEPTED if value == 1 else core.COMMAND_STATUS_REJECTED)
        await session.world.wait_until(lambda state: state.revision == 3, timeout=3)
        assert session.world.latest(Transform2DObservation).x == sim.x == 2
        session.disconnect("round finished")
        assert await task == TurnReport(2, 1, 0, 3)
        await asyncio.wait_for(session.closed.wait(), timeout=2)


async def test_deadline_budget_and_wrong_credential_close_without_replaying(server):
    sim = Simulator()
    with pytest.raises(grpc.aio.AioRpcError) as denied:
        await run(server, sim, token=TOKEN + "-wrong")
    assert denied.value.code() == grpc.StatusCode.UNAUTHENTICATED
    # Cancellation and the remote observation of EOF happen in different tasks.
    expiring, previous = await connect(server, sim, seconds=.5)
    with pytest.raises(TimeoutError):
        await expiring
    await asyncio.wait_for(previous.closed.wait(), timeout=2)
    assert sim.x == 0
    task, session = await connect(server, sim, max_commands=1)
    session.command(LOCOMOTION, Locomotion2DCommand(desired_move_x=1))
    await session.world.wait_until(lambda w: w.revision == 2, timeout=3)
    session.command(LOCOMOTION, Locomotion2DCommand(desired_move_x=1))
    with pytest.raises(ActorError, match="CommandLimitExceeded"):
        await task
    await asyncio.wait_for(session.closed.wait(), timeout=2)
    assert sim.x == 1


async def test_real_heartbeat_and_cancellation_release_session(server):
    task, session = await connect(server, Simulator())
    async with asyncio.timeout(3):
        while session.last_received_sequence < 4:
            await asyncio.sleep(.02)
    assert session.world.revision == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.wait_for(session.closed.wait(), timeout=2)

async def test_refusal_before_sending_handshake_never_calls_game(server):
    for _ in range(8):
        with pytest.raises(grpc.aio.AioRpcError) as denied:
            await play_turns(manifest(), server.registry, endpoint=f"http://127.0.0.1:{server.port}",
                             token=TOKEN + "-wrong", observe=pytest.fail, step=pytest.fail, seconds=3)
        assert denied.value.code() == grpc.StatusCode.UNAUTHENTICATED
        assert not server.sessions and not server.completed and not server.available


async def test_old_runtime_waiting_for_the_manifest_still_gets_exactly_one_handshake(standard):
    class Legacy(RuntimeServer):
        async def Connect(self, request_iterator, context):
            class WithoutEarlyHeaders:
                def invocation_metadata(self):
                    return tuple(k for k in context.invocation_metadata() if k[0] != "x-actor-early-headers")

                def __getattr__(self, name):
                    return getattr(context, name)

            async for response in super().Connect(request_iterator, WithoutEarlyHeaders()):
                yield response

    server = Legacy(standard, TOKEN, port=0)
    await server.start()
    try:
        task, session = await connect(server, Simulator(), seconds=3.)
        assert session.last_received_sequence == 3
        session.disconnect("legacy complete")
        assert await task == TurnReport(0, 0, 0, 1)
        await asyncio.wait_for(session.closed.wait(), timeout=2)
        assert len(server.completed) == 1
    finally:
        await server.stop()
