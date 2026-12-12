import asyncio
from dataclasses import replace

import pytest

from actor_runtime.brains import SequenceBrain, SkillCall
from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
from actor_runtime.errors import ActorError
from actor_runtime.reactions import MatchReactions, Reaction
from actor_runtime.skills import SkillError, SkillScheduler, reserve_skill
from test_episodes import Policy, eventually, private_registry
from test_skills import drive_registry, Drive


def wait():
    return SequenceBrain([SkillCall(skill_id="actor.wait", arguments={"duration_seconds": 20.})])


class ReactivePolicy(Policy):
    def __init__(self, limit=4):
        super().__init__()
        self.received = []
        self.spec = Reaction("test.private-procedure", self.message, limit)

    def reaction(self, brain):
        return self.spec

    def message(self, session):
        self.received.append(session.world.last_sequence)
        return {"value": "local-only-content"}


async def update(session):
    session.world.last_sequence += 1
    session.last_received_sequence += 1
    await session.world.notify()


async def test_match_reaction_honors_catalog_privacy_phase_and_cap(session):
    policy, registry = ReactivePolicy(limit=2), private_registry()
    controller = MatchEpisodeController(session, registry, wait, policy,
        limits=EpisodeLimits(restart_cooldown_seconds=.01))
    task = asyncio.create_task(controller.run())
    await eventually(lambda: controller._reactions.completed == 1 and controller.runner.brain.contexts)
    assert not any(s["id"] == policy.spec.skill_id
                   for s in controller.runner.brain.contexts[0].available_skills)
    assert not controller.report().get("reactions") and controller.runner._running
    assert (await controller.scheduler.run(policy.spec.skill_id, {"value": "x"})).reason == "skill_outside_lane"
    await session.world.notify()
    await asyncio.sleep(.025)
    assert len(policy.received) == 1
    policy.state = "suspended"
    await update(session)
    await eventually(lambda: len(controller._reports) == 1)
    assert len(policy.received) == 1
    policy.state, policy.key = "active", "second"
    await update(session)
    await eventually(lambda: controller._reactions.completed == 2)
    await update(session)
    await asyncio.sleep(.02)
    assert len(policy.received) == 2
    policy.state = "terminal"
    await update(session)
    result = await task
    report = controller.report()
    assert result.authoritative_terminal and result.episodes == 2
    assert result.decisions == sum(r["result"]["decision_count"] for r in report["episodes"]) + 2
    assert report["reactions"] == {"skill_id": policy.spec.skill_id, "attempts": 2, "completed": 2,
                                    "commands": 0, "during_work": 0}
    assert report["activity"]["parallel_seconds"]["reaction"] > 0
    assert sum(report["activity"]["wall_seconds"].values()) == pytest.approx(result.duration_seconds)
    assert "local-only-content" not in str(report)
    assert (await controller.scheduler.run(policy.spec.skill_id, {"value": "x"})).status == "succeeded"


@pytest.mark.parametrize("budget,allowed", [(1, 0), (12, 0), (13, 1), (14, 2)])
async def test_first_reserve_foreground_decisions_then_spend_the_balance(session, budget, allowed):
    policy = ReactivePolicy()
    controller = MatchEpisodeController(session, private_registry(), wait, policy,
                                           limits=EpisodeLimits(max_decisions=budget))
    task = asyncio.create_task(controller.run())
    await eventually(lambda: controller.runner and controller.runner.brain.contexts)
    for _ in range(4):
        await update(session)
        await asyncio.sleep(.02)
    await controller.cancel()
    result = await task
    assert result.status == "cancelled" and result.decisions == allowed + 1
    assert "reactions" not in controller.report() and len(policy.received) == allowed


async def test_cancel_drains_both_leases_and_revokes_late_background_commands(session):
    registry, policy = private_registry(), ReactivePolicy()
    skill = Drive("hang")
    registry.register(drive_registry(skill, timeout=10.).definition("test.drive"))
    policy.spec = Reaction("test.drive", lambda _: {})
    scheduler = SkillScheduler(session, registry)
    controller = MatchEpisodeController(session, registry, wait, policy, scheduler=scheduler)
    task = asyncio.create_task(controller.run())
    await eventually(lambda: skill.started.is_set() and scheduler.working_skill_metadata())
    await controller.cancel()
    assert (await task).status == "cancelled" and skill.cleanups == 1
    assert (await controller._reactions.side.run("test.drive", {})).reason == "skill_lane_closed"
    assert (await scheduler.run("actor.wait", {"duration_seconds": 0.})).status == "succeeded"


async def test_overlapping_command_capability_cannot_change_the_existing_scheduler(session):
    registry = drive_registry(Drive())
    registry.register(replace(registry.definition("test.drive"), skill_id="other.drive"))
    scheduler = SkillScheduler(session, registry)
    with pytest.raises(ValueError, match="same command"):
        async with reserve_skill(scheduler, "test.drive"):
            pytest.fail("Actuators overlap")
    assert (await scheduler.run("test.drive", {})).status == "succeeded"


async def test_reaction_cannot_change_identity_or_resurrect_a_different_phase(session):
    registry = private_registry()
    skill = Drive()
    registry.register(drive_registry(skill).definition("test.drive"))
    scheduler = SkillScheduler(session, registry)
    scheduler.execution_guard = lambda: True
    state = MatchReactions(scheduler)
    await state.attach(Reaction("test.drive", lambda _: {}))
    with pytest.raises(SkillError):
        async with reserve_skill(scheduler, "test.drive"):
            pass
    with pytest.raises(ActorError, match="same installed reaction"):
        await state.attach(Reaction("test.private-procedure", lambda _: {}))
    assert state.poll(asyncio.current_task(), spare=1)
    await state.pause()
    assert not skill.started.is_set() and not state.commands
    await state.close()


async def test_local_chooser_cannot_open_an_async_turn(session):
    async def lookup(_):
        return {}

    with pytest.raises(ValueError):
        Reaction("test.private-procedure", lookup)
    policy = ReactivePolicy()
    policy.spec = Reaction("test.private-procedure", lambda s: lookup(s))
    controller = MatchEpisodeController(session, private_registry(), wait, policy)
    result = await controller.run()
    assert result.status == "failed" and result.reason == "match_reaction_invalid"
    assert session.participation_controller is None


async def test_observation_driven_reply_while_steering_does_not_preempt_work(session):
    registry, policy = private_registry(), ReactivePolicy()
    drive = Drive("hang")
    registry.register(drive_registry(drive, timeout=20.).definition("test.drive"))
    policy.spec = Reaction("test.private-procedure", lambda _: {"value": "go"} if drive.started.is_set() else None)
    controller = MatchEpisodeController(session, registry, lambda: SequenceBrain([
        SkillCall(skill_id="test.drive", arguments={})]), policy)
    task = asyncio.create_task(controller.run())
    await eventually(lambda: drive.started.is_set())
    await update(session)
    await eventually(lambda: controller._reactions.completed == 1)
    assert drive.cleanups == 0 and controller.scheduler.working_skill_metadata()["skill_id"] == "test.drive"
    policy.state = "terminal"
    await update(session)
    result = await task
    assert result.status == "completed" and drive.cleanups == 1 and result.decisions == 2
    assert controller.report()["reactions"]["during_work"] == 1
