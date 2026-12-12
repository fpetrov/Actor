import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from actor_autonomy import Call, Check, Invoke, JobQueue, Recipe
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import pb
from actor_vigil.jobs import port, progress
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        await observe(session, role="werewolf", work={"shop": {"x": 99, "y": 99}},
                      available=[pb.ACTION_KIND_BUY])
        yield session
    finally:
        session.close()


def order():
    return Recipe(name="bread", steps=(Call(action=Invoke(name="vigil.market",
        arguments={"item": "Bread", "max_spend": 2}), expect=(Check(fact="item.bread", value=1),)),))


def navigation():
    return Recipe(name="seek", steps=(Call(action=Invoke(name="vigil.navigate",
        arguments={"place": "point", "x": 350, "y": 45})),))


async def test_port_projection_validates_entire_recipe_before_dispatch(guest):
    env = port(guest)
    path = Path(__file__).resolve().parents[2] / "examples/vigil/provision.json"
    script = Recipe.decode(path.read_bytes()).checked(env)
    frame = env.read()
    assert len(script.steps) == 4 and frame.facts["role"] == "werewolf"
    assert "vigil.market" in frame.legal and frame.facts["item.bread"] == 0
    for name, arguments in (("actor.wait", {"duration_seconds": 1}), ("vigil.market", {"item": "Bread"}),
                            ("vigil.interact", {"operation": "start"})):
        with pytest.raises((ValueError, ValidationError)):
            Recipe(name="bad", steps=(Call(action=Invoke(name=name, arguments=arguments)),)).checked(env)
    assert not guest.next_command_id


async def test_macro_uses_real_skill_lease_and_fresh_authority_readback(guest):
    async with JobQueue(port(guest)) as q, asyncio.timeout(2):
        handle = q.submit(order())
        assert (await acknowledge(guest)).kind == pb.ACTION_KIND_BUY
        await observe(guest, coins=1, inventory=[{"slot": 1, "item": "Bread", "count": 1}])
        result = await handle.wait()
        assert result.status == "succeeded" and result.calls == result.confirmed == 1


async def test_real_scheduler_preemption_and_generation_boundary(guest):
    scheduler = SkillScheduler(guest, SkillRegistry.discover())
    async with JobQueue(port(guest, scheduler)) as q, asyncio.timeout(2):
        original = q.submit(navigation())
        assert not (await acknowledge(guest)).stop
        urgent = q.submit(order(), priority=95, interrupt=True)
        assert (await acknowledge(guest)).stop
        assert (await original.wait()).reason == "preempted"
        assert (await acknowledge(guest)).kind == pb.ACTION_KIND_BUY
        await observe(guest, "night", coins=1, inventory=[{"slot": 1, "item": "Bread", "count": 1}])
        assert (await urgent.wait()).reason == "generation_changed"
        assert not scheduler.working_skill_metadata() and scheduler.execution_guard is None


async def test_time_is_not_progress_and_disconnection_does_not_score(guest):
    env = port(guest)
    first = env.read()
    await observe(guest, clock=.54)
    assert progress(None, first, env.read()) == 0
    async with JobQueue(env) as q, asyncio.timeout(2):
        job = q.submit(navigation())
        await acknowledge(guest)
        guest.close()
        assert (await job.wait()).reason == "truncated"
        assert not env.read().outcome


@pytest.mark.parametrize("close", [False, True])
async def test_projected_wait_ignores_dropped_owner_frames_and_wakes_on_close(guest, close):
    env = port(guest)
    first = env.read()
    await observe(guest, owner="different-seat")
    assert guest.world.last_sequence > first.sequence == env.read().sequence
    real = asyncio.create_task(env.wait_newer(first))
    try:
        # A succession of filtered frames must not resolve a waiter with
        # the previous observation or cause a read loop.
        for _ in range(4):
            await observe(guest, owner="different-seat")
            await asyncio.sleep(0)
        done, _ = await asyncio.wait([real], timeout=.02)
        assert not done
        if close:
            guest.close()
        else:
            await observe(guest, phase="night")
        result = await asyncio.wait_for(real, 1)
        if close:
            assert result.status == "truncated"
        else:
            assert result.sequence == guest.world.last_sequence and result.facts["phase"] == "night"
    finally:
        real.cancel()
        await asyncio.gather(real, return_exceptions=True)


async def test_game_adapter_conformance_requires_a_readback_after_the_purchase(guest):
    from actor_autonomy import Operation
    from actor_autonomy.conformance import check_environment

    async def shop():
        command = await acknowledge(guest)
        assert command.kind == pb.ACTION_KIND_BUY
        await observe(guest, coins=1, inventory=[{"slot": 1, "item": "Bread", "count": 1}])

    def confirmed(a, b, effect):
        return a.facts["coins"] - b.facts["coins"] == 2 and b.facts["item.bread"] == 1

    async with asyncio.TaskGroup() as group:
        group.create_task(shop())
        result = await check_environment(port(guest), Operation("vigil.market", {"item": "Bread", "max_spend": 2}),
                                         invalid=Operation("vigil.market", {"item": "Bread"}),
                                         verify=confirmed, writes=lambda: guest.next_command_id)
    assert result.writes == 1 and result.revisions > 0
