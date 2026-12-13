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


async def start(guest, knowledge=(), *, company_profile=None, snapshot_age=None):
    policy = VigilMatchPolicy()
    registry = SkillRegistry.discover()
    registry.availability_filter = policy.skill_available
    catalog = registry.catalog(guest)
    obj = Objective(text="Play a watch")
    brains = BrainRegistry.discover()
    brain = (brains.create("vigil-company", model=str(company_profile)) if company_profile is not None
             else brains.create("vigil-social"))
    await brain.start(obj, catalog)
    now = None
    if snapshot_age is not None:
        now = guest.world.latest_entry(pb.WatchObservation, capability_id=WATCH).received_at + snapshot_age
    ctx = build_decision_context(guest, obj, catalog, decision_index=1, event_cursor=0, now=now,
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


@pytest.mark.parametrize("age", [.2, .999, 1.])
async def test_real_sighting_outlives_eviction_but_claim_and_other_scope_cannot_vote_for_you(guest, age):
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
        # Compare the six records on the same vote frame. Plugin discovery
        # time must not turn only the final records into stale snapshots.
        brain, ctx = await start(guest, [{**record, **change}], snapshot_age=age)
        decision = await brain.decide(ctx)
        if age >= 1:
            assert decision.skill_id == "vigil.monitor" and brain.perspective is None
            await brain.close()
            continue
        assert decision.skill_id == "vigil.interact"
        assert decision.arguments == {"operation": "vote", "index": expected}
        assert len(brain.perspective.book.events) == 1
        await brain.close()


async def test_evicted_mirror_results_exclude_two_candidates_but_an_alibi_cannot(guest):
    policy = VigilMatchPolicy()
    await observe(guest, earshot=book(*[dict(number=i, day=1, kind="sight_clear", person=i+1)
                                       for i in (1, 2)]))
    store = WorkingKnowledge(policy.evaluate(guest).scope_id)
    policy.observe(guest, store)
    records = list(store.context())
    seats = [dict(number=ref + 1, person_ref=ref, name=f"P{ref}") for ref in (1, 2, 3, 4)]
    other = dict(number=28, day=1, kind="talk", person=4, words="Привет!")
    await observe(guest, "voting", earshot=book(other), available=[pb.ACTION_KIND_VOTE],
                  council={"self": 2, "seats": seats})
    for change, expected in (({}, 5), (dict(kind="player_claim"), 0), (dict(kind="hypothesis"), 0)):
        brain, ctx = await start(guest, [{**r, **change} for r in records], snapshot_age=.2)
        decision = await brain.decide(ctx)
        assert decision.arguments == {"operation": "vote", "index": expected}
        assert brain.perspective.book.cleared == ({2, 3} if expected else set())
        assert not brain.perspective.book.direct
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


async def test_company_keeps_moving_while_a_new_listener_arrives(guest):
    import asyncio
    from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
    from vigil_cases import acknowledge

    registry = BrainRegistry.discover()
    policy = VigilMatchPolicy()
    controller = MatchEpisodeController(guest, SkillRegistry.discover(),
        lambda: registry.create("vigil-company"), policy, limits=EpisodeLimits(duration_seconds=6))
    public = dict(clock=.57, works=2, coins=0, work={"belfry": {"x": 400, "y": 100}},
                  available=[pb.ACTION_KIND_SAY], earshot=book(available=("talk",)))
    await observe(guest, **public)
    pending = asyncio.create_task(controller.run())
    try:
        async with asyncio.timeout(4):
            step = await acknowledge(guest)
            assert isinstance(step, pb.NavigateCommand) and not step.stop
            public["nearby"] = {"people": [dict(ref=2, addressable=["talk"], at=dict(x=105, y=100))]}
            await observe(guest, **public)
            voice = await acknowledge(guest)
            assert isinstance(voice, pb.VoiceCommand) and voice.target == 2
            assert controller.scheduler.working_skill_metadata()["skill_id"] == "vigil.navigate"
            echo = dict(kind=voice.voice, person=1, target=voice.target, number=1, day=1, words=voice.text)
            await observe(guest, **{**public, "earshot": book(echo, cooldown=2.3), "available": []})
            while not controller._reactions.completed:
                assert not pending.done()
                await asyncio.sleep(.01)
            assert "reactions" not in controller.report()
            assert controller.scheduler.working_skill_metadata()["skill_id"] == "vigil.navigate"
            await observe(guest, "ended", result="village", works=2)
            result = await pending
            assert result.status == "completed" and result.decisions == 2
            assert controller.report()["reactions"] == {
                "skill_id": "vigil.say", "attempts": 1, "commands": 1, "completed": 1, "during_work": 1}
            assert voice.text not in str(controller.report())
    finally:
        await controller.cancel()
        await pending


async def test_installed_company_hears_a_late_opinion_and_still_casts_a_sealed_vote(guest):
    import asyncio
    from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
    from actor_vigil.dialogue import Statement, interpret, vocabulary
    from vigil_cases import acknowledge

    brains = BrainRegistry.discover()
    controller = MatchEpisodeController(guest, SkillRegistry.discover(),
        lambda: brains.create("vigil-company"), VigilMatchPolicy(),
        limits=EpisodeLimits(duration_seconds=6, restart_cooldown_seconds=.15))
    names = {i: f"P{i}" for i in range(1, 5)}
    seats = [dict(number=i, person_ref=i, name=name) for i, name in names.items()]
    council = dict(self=1, seats=seats)
    rows = [dict(number=1, day=1, kind="council", person=2, words="Кто что видел?")]

    async def listen(left, ready=True):
        await observe(guest, "discussion", players=4, earshot=book(*rows), council=council,
                      phase_duration_seconds=60, phase_seconds_left=left,
                      available=[pb.ACTION_KIND_SPEAK] if ready else [])

    await listen(57)
    pending = asyncio.create_task(controller.run())
    try:
        async with asyncio.timeout(4):
            while not controller._reactions.started:
                assert not pending.done()
                await asyncio.sleep(.01)
            assert not controller._reactions.attempts
            rows[0]["age"] = 52.
            rows.append(dict(number=2, day=1, kind="council", person=2, words="Думаю, что P1 — волк."))
            await listen(5)
            defence = await acknowledge(guest)
            assert isinstance(defence, pb.VoiceCommand) and defence.voice == "council" and not defence.target
            assert interpret(defence.text, vocabulary(names)) == Statement("deny")
            rows.append(dict(number=3, day=1, kind="council", person=1, words=defence.text))
            seats[0]["words"] = defence.text
            await listen(4.8, ready=False)
            while not controller._reactions.completed:
                assert not pending.done()
                await asyncio.sleep(.01)
            await listen(2)
            await observe(guest, "voting", players=4, earshot=book(*rows), council=council,
                          phase_duration_seconds=18, phase_seconds_left=18, available=[pb.ACTION_KIND_VOTE])
            ballot = await acknowledge(guest)
            assert ballot.kind == pb.ACTION_KIND_VOTE and ballot.index != 1
            await observe(guest, "voting", players=4, earshot=book(*rows), phase_seconds_left=17,
                          phase_duration_seconds=18, council=dict(council, voted=True, own_choice=ballot.index))
            await observe(guest, "ended", result="village")
            assert (await pending).status == "completed"
            reaction = controller.report()["reactions"]
            assert reaction["commands"] == reaction["completed"] == reaction["attempts"] == 1
            assert all(row["words"] not in str(controller.report()) for row in rows)
    finally:
        await controller.cancel()
        await pending


async def test_company_does_not_restart_a_conversation_or_bind_an_unrelated_brain(guest):
    registry = BrainRegistry.discover()
    policy = VigilMatchPolicy()
    assert policy.reaction(registry.create("vigil-social")) is None
    await observe(guest, clock=.30, earshot=book(available=("talk",)), available=[pb.ACTION_KIND_SAY],
                  nearby={"people": [dict(ref=2, addressable=["talk"], at=dict(x=105, y=100))]})
    store = WorkingKnowledge(policy.evaluate(guest).scope_id)
    policy.observe(guest, store)
    first = registry.create("vigil-company")
    lane = policy.reaction(first)
    assert lane.decide(guest)["target"] == 2
    assert first.seat.initiative.log[-1]["topic"] == "introduction"
    await first.close()
    assert first.seat is None
    second = registry.create("vigil-company")
    assert policy.reaction(second) is lane
    second.seat.initiative.last_try = -5.
    assert lane.decide(guest) is None
    assert len(second.seat.initiative.log) == 1
    await second.close()


async def test_loaded_mind_can_choose_silence_and_cannot_change_mid_watch(guest, tmp_path):
    from actor_runtime.errors import ActorError
    from actor_vigil import strategy
    from actor_vigil.counsel import SITUATIONS

    teachers = {"teacher": {k: "silence" if "silence" in s.actions else s.actions[-1]
                            for k, s in SITUATIONS.items()}}
    profile = strategy.build(mode="ensemble", teachers=teachers, sources={"language": "0" * 64})
    file = tmp_path / "choice.json"
    file.write_bytes(profile.encode())
    registry = BrainRegistry.discover()
    policy = VigilMatchPolicy()
    await observe(guest, clock=.30, earshot=book(available=("talk",)), available=[pb.ACTION_KIND_SAY],
                  nearby={"people": [dict(ref=2, addressable=["talk"], at=dict(x=105, y=100))]})
    store = WorkingKnowledge(policy.evaluate(guest).scope_id)
    policy.observe(guest, store)
    brain = registry.create("vigil-company", model=str(file))
    lane = policy.reaction(brain)
    await brain.start(None, ())
    assert not lane.decide(guest)
    assert brain.seat.initiative.log[-1]["choice"] == "silence"
    assert brain.report()["strategy_sha256"] == profile.sha256
    assert brain.report()["watch_sources"] == {"ensemble": 1}
    await brain.close()
    assert "silence" not in str(brain.report())
    assert policy.reaction(registry.create("vigil-company", model=str(file))) is lane
    with pytest.raises(ActorError, match="strategy_changed"):
        policy.reaction(registry.create("vigil-company"))


async def test_installed_first_job_survives_episode_restart_without_another_purchase(guest, tmp_path):
    from actor_vigil import strategy

    await observe(guest, players=4, trade=2, clock=.30, field_order_required=True, earshot=book(available=("talk",)),
                  available=[pb.ACTION_KIND_SAY],
                  work={"order": {"destination": {"x": 140, "y": 100}}, "shop": {"x": 200, "y": 100}},
                  nearby={"sites": [{"kind": "cache", "at": {"x": 190, "y": 100}}]})
    regular, ctx = await start(guest)
    assert (await regular.decide(ctx)).skill_id == "vigil.field_order"
    await regular.close()
    profile = strategy.build(mode="rules", first_jobs=["order", "order", "provision", "order", "order", "order"],
                             sources={"opening": "a" * 64})
    file = tmp_path / "opening.json"
    file.write_bytes(profile.encode())
    registry = BrainRegistry.discover()
    owner = VigilMatchPolicy()
    owner.observe(guest, WorkingKnowledge(owner.evaluate(guest).scope_id))
    for expected in ("vigil.market", "vigil.field_order"):
        brain = registry.create("vigil-company", model=str(file))
        owner.reaction(brain)
        await brain.start(None, ())
        selected = await brain.decide(ctx)
        assert selected.skill_id == expected
        assert brain.report().get("first_provision", 0) == int(expected == "vigil.market")
        assert brain.seat.first_job.decided
        await brain.close()


async def test_profile_allows_a_bounded_listening_monitor_and_does_not_hold_work_forever(guest, tmp_path):
    from actor_vigil import strategy

    path = tmp_path / "listen.json"
    path.write_bytes(strategy.build(mode="rules", clarify="pause").encode())
    voices = ("talk", "whisper", "aside")
    await observe(guest, clock=.30, field_order_required=True, earshot=book(available=voices),
                  available=[pb.ACTION_KIND_SAY], work={"order": {"destination": {"x": 140, "y": 100}}},
                  nearby={"people": [dict(ref=2, addressable=voices, at=dict(x=108, y=100))]})
    brain, ctx = await start(guest, company_profile=path)
    brain.perspective = brain.new_perspective()
    brain.perspective.clock = lambda: 50.
    assert (await brain.decide(ctx)).skill_id == "vigil.say"
    monitor = await brain.decide(ctx)
    assert monitor.skill_id == "vigil.monitor"
    assert monitor.arguments == {"reason": "listening", "seconds": .25}
    assert SkillRegistry.discover().validate_call(guest, monitor.skill_id, monitor.arguments)
    brain.perspective.clock = lambda: 55.
    assert (await brain.decide(ctx)).skill_id == "vigil.field_order"
    assert brain.report()["conversation_waits"] == 1
    await brain.close()


@pytest.mark.parametrize("provider,bound", [("vigil-social", False), ("vigil-company", False),
                                            ("vigil-company", True)])
async def test_only_a_bound_company_delegates_discussion_listening(guest, provider, bound):
    council = dict(self=1, seats=[dict(number=i, person_ref=i, name=f"P{i}") for i in range(1, 5)])
    opening = book(dict(person=2, number=1, day=1, kind="council", words="Кто что видел?"))
    await observe(guest, "discussion", players=4, council=council, earshot=opening, phase_seconds_left=57,
                  phase_duration_seconds=60, available=[pb.ACTION_KIND_SPEAK])
    plain, context = await start(guest)
    await plain.close()
    brain = BrainRegistry.discover().create(provider)
    if bound:
        policy = VigilMatchPolicy()
        policy.observe(guest, WorkingKnowledge(policy.evaluate(guest).scope_id))
        assert policy.reaction(brain) is not None
    await brain.start(None, ())
    monitor = await brain.decide(context)
    assert monitor.skill_id == "vigil.monitor"
    expected = {"reason": "council", "seconds": 8.}
    if bound:
        expected["parallel_voice"] = True
    assert monitor.arguments == expected
    assert SkillRegistry.discover().validate_call(guest, monitor.skill_id, monitor.arguments)
    await brain.close()


@pytest.mark.parametrize("mode,clock,expected", [
    ("visit_late", .5, "person"), ("visit_late", .58, "belfry"), ("visit", .58, None), ("stay", .5, None)])
async def test_installed_brain_can_visit_but_cannot_assume_a_conversation(guest, tmp_path, mode, clock, expected):
    from actor_vigil import strategy
    people = [] if expected == "belfry" else [dict(ref=2, addressable=("talk",), at=dict(x=230, y=100))]
    await observe(guest, players=4, role="vampire", runes=3, clock=clock, coins=5,
                  earshot=book(available=("talk", "whisper", "aside")), available=[pb.ACTION_KIND_SAY],
                  work={"belfry": {"x": 400, "y": 170}}, nearby={"people": people})
    file = tmp_path / "visit.json"
    file.write_bytes(strategy.build(mode="rules", conduct=mode).encode())
    brain, ctx = await start(guest, company_profile=file)
    action = await brain.decide(ctx)
    report = brain.report()
    assert report.get("visit_plans", 0) == int(expected is not None)
    if expected:
        assert action.skill_id == "vigil.navigate" and action.arguments["place"] == expected
        assert action.arguments["visit_after"] == 0 and action.arguments["visit_late"]
        assert SkillRegistry.discover().validate_call(guest, action.skill_id, action.arguments)
    else:
        assert action.skill_id in ("actor.wait", "vigil.monitor")
    await brain.close()
