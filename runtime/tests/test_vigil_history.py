"""An active vote must survive a busy, valid, multilingual conversation."""
from dataclasses import replace
import json
import time

import pytest
from google.protobuf.json_format import MessageToDict
from pydantic import ValidationError

from actor_runtime.brains import BrainRegistry
from actor_runtime.objectives import Objective
from actor_runtime.skills import SkillRegistry
from actor_runtime.snapshots import (
    ContextSelection, HistoryTail, _record, build_decision_context,
)
from actor_vigil import COUNCIL, WATCH, pb
from actor_vigil.match import VigilMatchPolicy
from actor_vigil.social_brain import owner_view
from vigil_cases import connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        yield session
    finally:
        session.close()


def context(guest, selection=None, **limits):
    policy = VigilMatchPolicy()
    obj = Objective(text="Play a watch")
    registry = SkillRegistry.discover()
    registry.availability_filter = policy.skill_available
    selected = selection or policy.context_selection(guest)
    return build_decision_context(guest, obj, registry.catalog(guest), selection=selected, **limits)


def watch(ctx):
    return next(r for r in ctx.observations if r.capability_id == WATCH)


async def full_conversation(guest, letter="щ", length=90):
    names = {i: "ВасилисаСоловьёва" + str(i) for i in range(1, 9)}
    participants = [dict(ref=i, name=name) for i, name in names.items()]
    seats = [dict(number=i, person_ref=i, name=name) for i, name in names.items()]
    lines = [dict(number=i + 100, day=1, age=38.51582 - i * 1.625, kind="council",
                  person=i % 8 + 1, name=names[i % 8 + 1], words=letter * length) for i in range(24)]
    await observe(guest, phase="voting", players=8, trade=2, coins=8, clock=.7102308943,
        position=dict(x=350.42175, y=134.453), phase_seconds_left=6.542, works=2,
        earshot=dict(self=1, participants=participants, channels=["talk", "whisper", "aside", "call", "council"],
                     recent=lines), council=dict(self=1, seats=seats), weather="fog",
        inventory=[dict(slot=i, count=2, item="Bandage") for i in range(1, 6)],
        notice="Голосуйте за виновного.", available=[pb.ACTION_KIND_VOTE])
    return guest.world.latest(pb.WatchObservation, capability_id=WATCH)


@pytest.mark.parametrize("letter,wire_overflow", [("щ", False), ("—", True)])
async def test_vote_survives_json_or_wire_pressure(guest, letter, wire_overflow):
    source = await full_conversation(guest, letter)
    assert (source.ByteSize() > 8192) == wire_overflow
    original = source.SerializeToString()
    raw = MessageToDict(source)
    default = watch(context(guest, ContextSelection(omit_default_fields=True)))
    assert default.value is None and default.truncated and default.history_omitted is None
    ctx = context(guest)
    row = watch(ctx)
    assert row.truncated and 0 < row.history_omitted < 12
    assert len(json.dumps(row.value, ensure_ascii=False, separators=(",", ":")).encode()) <= 8192
    raw["earshot"]["recent"] = raw["earshot"]["recent"][row.history_omitted:]
    assert row.value == raw
    assert owner_view(ctx).watch.available == [pb.ACTION_KIND_VOTE]
    assert guest.world.latest(pb.WatchObservation, capability_id=WATCH).SerializeToString() == original
    brain = BrainRegistry.discover().create("vigil-social")
    await brain.start(ctx.objective, ctx.available_skills)
    try:
        call = await brain.decide(ctx)
        assert call.skill_id == "vigil.interact" and call.arguments["operation"] == "vote"
    finally:
        await brain.close()


@pytest.mark.parametrize("length", [45, 90])
async def test_global_and_payload_limits_compose_without_losing_metadata(guest, length):
    source = await full_conversation(guest, "—", length)
    ample = context(guest)
    before = watch(ample).history_omitted or 0
    assert bool(before) == (length == 90)
    limit = ample.external_bytes - 890
    ctx = context(guest, max_external_bytes=limit)
    assert ctx.external_bytes <= limit
    # During the ballot, Nearby and Work are not in the selected phase.
    assert ctx.observations_omitted == ample.observations_omitted == 2
    assert {row.capability_id for row in ctx.observations} == {COUNCIL, WATCH}
    removed = watch(ctx).history_omitted
    assert before < removed < 24
    active = owner_view(ctx)
    assert active.watch.earshot.recent == source.earshot.recent[removed:]
    assert len(active.council.seats) == 8
    # Never credit unmarked or impossible partial histories as ordinary state.
    for bad in (None, 200):
        updated = [r if r.capability_id != WATCH else r.model_copy(update={"history_omitted": bad})
                   for r in ctx.observations]
        assert owner_view(ctx.model_copy(update={"observations": updated})) is None


async def test_no_unmarked_partial_list_and_no_invalid_path_guessing(guest):
    await full_conversation(guest, "—")
    for cap, path in ((COUNCIL, ("earshot", "recent")), (WATCH, ("earshot", "channels")),
                      (WATCH, ("invalid",)), (WATCH, ("earshot",)), (WATCH, ("inventory", "slot"))):
        selection = ContextSelection(history_tail=HistoryTail(capability_id=cap, path=path))
        row = watch(context(guest, selection))
        assert row.value is None and row.truncated and row.history_omitted is None
    with pytest.raises(ValidationError):
        HistoryTail(capability_id=WATCH, path=())
    for limits in (dict(max_payload_bytes=512), dict(max_external_bytes=2000)):
        row = watch(context(guest, **limits))
        assert row.value is None and row.truncated and row.history_omitted is None
    await observe(guest, notice="т" * 240, earshot=dict(self=1, recent=[
        dict(number=i, kind="call", words="Рядом") for i in (1, 2)]))
    row = watch(context(guest, max_payload_bytes=420))
    assert row.value is None and row.truncated and row.history_omitted is None


async def test_expired_history_is_never_disclosed(guest):
    await full_conversation(guest)
    entry = guest.world.latest_entry(pb.WatchObservation, capability_id=WATCH)
    expired = replace(entry, expires_at_unix_ms=1)
    tail = VigilMatchPolicy().context_selection(guest).history_tail
    row = _record(expired, time.monotonic(), 8192, history_tail=tail)
    assert row.expired and row.value is None and row.history_omitted is None
