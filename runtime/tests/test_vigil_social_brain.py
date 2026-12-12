"""The same installed Brain boundary as actorctl, including private memory."""
import pytest

from actor_runtime.brains import BrainRegistry, SkillPlan
from actor_runtime.knowledge import WorkingKnowledge
from actor_runtime.objectives import Objective
from actor_runtime.skills import SkillRegistry
from actor_runtime.snapshots import build_decision_context
from actor_vigil import WATCH, pb
from actor_vigil.match import VigilMatchPolicy
from vigil_cases import connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        yield session
    finally:
        session.close()


async def start(guest, knowledge=()):
    policy = VigilMatchPolicy()
    registry = SkillRegistry.discover()
    registry.availability_filter = policy.skill_available
    catalog = registry.catalog(guest)
    obj = Objective(text="Play a watch")
    brain = BrainRegistry.discover().create("vigil-social")
    await brain.start(obj, catalog)
    ctx = build_decision_context(guest, obj, catalog, decision_index=1, event_cursor=0,
                                 selection=policy.context_selection(guest), working_knowledge=knowledge)
    return brain, ctx


def book(*lines, **kwargs):
    return dict(self=1, participants=[dict(ref=i, name=f"P{i}") for i in (1, 2, 3, 4)],
                channels=("talk", "whisper", "call", "aside", "council"), recent=lines, **kwargs)


async def test_installed_brain_opens_once_then_starts_private_work(guest):
    voices = ("talk", "whisper", "aside")
    await observe(guest, clock=.30, field_order_required=True, earshot=book(available=voices),
                  available=[pb.ACTION_KIND_SAY], work={"order": {"destination": {"x": 140, "y": 100}}},
                  nearby={"people": [dict(ref=2, addressable=voices, at=dict(x=108, y=100))]})
    brain, ctx = await start(guest)
    call = await brain.decide(ctx)
    assert call.skill_id == "vigil.say" and call.arguments["target"] == 2
    assert SkillRegistry.discover().validate_call(guest, call.skill_id, call.arguments)
    work = await brain.decide(ctx)
    assert work.skill_id == "vigil.field_order"
    # Ambiguous result cannot trigger a duplicate purchase/order.
    bad = ctx.model_copy(update={"previous_skill_result": {"skill_id": work.skill_id,
        "status": "timed_out", "commands_sent": 3}})
    assert (await brain.decide(bad)).skill_id == "vigil.monitor"
    await brain.close()
    assert brain.perspective is None
    assert set(brain.report()) == {"closed", "provider", "speech", "decisions", "work", "monitor"}


@pytest.mark.parametrize("change", [
    {"stale": True}, {"expired": True}, {"opaque": True}, {"entity_id": "someone"},
    {"sequence": 876}, {"revision": 99}, {"age_seconds": 2.}, {"type_url": "wrong"},
    {"truncated": True}, {"value": {"unknown": 32}}, {"value": {"stamp": {"day": 42}}},
])
async def test_incomplete_or_mixed_snapshots_do_not_trigger_action(guest, change):
    await observe(guest, work={"shop": {"x": 140, "y": 100}})
    brain, ctx = await start(guest)
    ctx = ctx.model_copy(update={"observations": [
        row if row.capability_id == WATCH else row.model_copy(update=change) for row in ctx.observations]})
    assert (await brain.decide(ctx)).skill_id == "vigil.monitor"
    assert brain.perspective is None


async def test_real_sighting_outlives_eviction_but_claim_and_other_scope_cannot_vote_for_you(guest):
    policy = VigilMatchPolicy()
    sight = dict(number=1, day=1, kind="sight_rune", person=3)
    await observe(guest, earshot=book(sight))
    store = WorkingKnowledge(policy.evaluate(guest).scope_id)
    policy.observe(guest, store)
    record, = store.context()
    seats = [dict(number=ref + 1, person_ref=ref, name=f"P{ref}") for ref in (1, 2, 3, 4)]
    other = dict(number=28, day=1, kind="talk", person=4, words="Привет!")
    await observe(guest, "voting", earshot=book(other), available=[pb.ACTION_KIND_VOTE],
                  council={"self": 2, "seats": seats})
    for change, expected in (({}, 4), (dict(kind="player_claim"), 0), (dict(kind="hypothesis"), 0),
                             (dict(source_actor_id="stranger"), 0), (dict(id="claim-1"), 0),
                             (dict(content={**record["content"], "round": 3}), 0)):
        brain, ctx = await start(guest, [{**record, **change}])
        decision = await brain.decide(ctx)
        assert decision.skill_id == "vigil.interact"
        assert decision.arguments == {"operation": "vote", "index": expected}
        assert len(brain.perspective.book.events) == 1
        await brain.close()


async def test_critical_care_precedes_conversation_and_safe_plan_is_bounded(guest):
    await observe(guest, phase="night", can_move=True, inventory=[dict(slot=3, item="Bread", count=1)],
                  nearby={"people": [dict(ref=2, at=dict(x=108, y=100), wounded=True)]},
                  available=[pb.ACTION_KIND_SELECT, pb.ACTION_KIND_USE])
    brain, ctx = await start(guest)
    plan = await brain.decide(ctx)
    assert isinstance(plan, SkillPlan)
    assert [s.arguments["operation"] for s in plan.steps] == ["select", "use"]
    await observe(guest, phase="night", can_move=True, earshot=book(available=["call", "talk"]),
                  inventory=[dict(slot=3, item="Bandage", count=1)],
                  nearby={"people": [dict(ref=2, at=dict(x=108, y=100), wounded=True),
                                     dict(ref=3, at=dict(x=108, y=102), addressable=["call", "talk"])]},
                  available=[pb.ACTION_KIND_RESCUE, pb.ACTION_KIND_SAY])
    brain, ctx = await start(guest)
    call = await brain.decide(ctx)
    assert call.arguments == {"operation": "rescue"}
