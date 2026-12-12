"""Joint-step tests with a scripted parallel game and an optional real game."""
import asyncio
from types import SimpleNamespace

import pytest

from actor_autonomy import Environment, Operation
from actor_autonomy.conformance import check_environment
from actor_autonomy.director import Agenda, Director
from actor_pettingzoo import ParallelMatch, controller


class Twins:
    """Finish p on the first joint step and q on the second."""
    def __init__(self):
        self.sent = []
        self.closed = 0

    def reset(self, seed):
        self.seed = seed
        self.agents = ["p", "q"]
        observations = {"p": {"key": "p", "action_mask": [1, 1]}, "q": {"key": "q"}}
        return observations, {"p": {"secret": 1}, "q": {"action_mask": [0, 1, 0]}}

    def action_space(self, owner):
        return SimpleNamespace(n={"p": 2, "q": 3}[owner], shape=(), start=0)

    def step(self, actions):
        assert list(actions) == self.agents
        self.sent.append(actions)
        self.agents.pop(0)
        if self.agents:
            return ({"q": {"key": "q"}}, {"q": 2, "p": -2}, {"p": True, "q": False},
                    {"q": False, "p": False}, {"q": {"action_mask": [0, 0, 1]}})
        return {}, {"q": -1}, {"q": True}, {"q": False}, {}

    def close(self):
        self.closed += 1


def project(owner, obs):
    assert obs["key"] == owner
    return {"mine": obs["key"]}


def match(env, *, max_steps=8, project=project):
    return ParallelMatch(env, "episode", seed=123, project=project,
                         outcome=lambda a, score: "won" if score > 0 else "lost", max_steps=max_steps)


def first(_, port):
    return controller(port, lambda f: f.legal[0])


def submit(port):
    frame = port.read()
    return port.dispatch(Operation(frame.legal[0]), frame, None)


async def test_joint_order_private_wait_duplicate_and_replay():
    env = Twins()
    with match(env) as game:
        p, q = map(game.seat, game.owners)
        assert all(isinstance(port, Environment) for port in (p, q))
        a, b = p.read(), q.read()
        assert a.legal == ("act.0", "act.1") and b.legal == ("act.1",)
        assert a.facts == {"mine": "p", "turn": True, "score": 0., "reward": 0.}
        assert b.facts["mine"] == "q"
        with pytest.raises(ValueError):
            await q.dispatch(Operation("act.1", {"target": 0}), b, None)
        for op, frame in ((Operation("act.1"), a), (Operation("act.0"), b)):
            assert not (await q.dispatch(op, frame, None)).confirmed
        submitted = asyncio.create_task(submit(q))
        waiting = asyncio.create_task(p.wait_newer(a))
        await asyncio.sleep(0)
        assert not submitted.done() and not waiting.done() and not env.sent
        assert p.read() == a and q.read() == b
        assert (await submit(q)).code == "already_submitted"
        with pytest.raises(RuntimeError):
            await game.run(first)
        with pytest.raises(RuntimeError):
            game.turns("q")
        assert (await submit(p)).confirmed and (await submitted).confirmed
        assert (await waiting).status == "terminated"
        assert env.sent == [{"p": 0, "q": 1}]
        assert not (await p.dispatch(Operation("act.0"), a, None)).confirmed
        assert not (await q.dispatch(Operation("act.2"), b, None)).confirmed
        assert q.read().legal == ("act.2",)
        with pytest.raises(RuntimeError):
            game.turns("p")
        assert (await submit(q)).confirmed
        assert env.sent[-1] == {"q": 2}
    assert env.seed == 123 and env.closed == 1
    assert [t.reward for t in game.turns("p")] == [-2]
    x, y = game.turns("q")
    assert x.before == b and x.after == y.before and y.after.facts["score"] == 1
    assert y.after.status == "terminated" and not y.after.legal


async def test_directors_survive_elimination_without_requiring_a_dead_step():
    env = Twins()
    with match(env) as game:
        answer = await game.run(first, seconds=1)
    assert [r.outcome for r in answer.values()] == ["lost", "won"]
    assert [r.confirmed for r in answer.values()] == [1, 2]
    assert env.sent == [{"p": 0, "q": 1}, {"q": 2}]


async def test_round_cutoff_keeps_rewards_without_inventing_winners():
    env = Twins()
    with match(env, max_steps=1) as game:
        answer = await game.run(first)
    assert answer["p"].outcome == "lost" and answer["p"].confirmed == 1
    assert answer["q"].reason == "truncated" and answer["q"].outcome is None
    assert len(env.sent) == 1 and game.turns("q")[0].reward == 2
    assert game.turns("q")[0].after.status == "truncated"


@pytest.mark.parametrize("reschedule", [False, True])
async def test_cancel_before_last_arrival_never_commits_stale_action(reschedule):
    env = Twins()
    with match(env) as game:
        p, q = map(game.seat, game.owners)
        frozen = q.read()
        partial = asyncio.create_task(submit(p))
        await asyncio.sleep(0)
        partial.cancel()
        if reschedule:
            await asyncio.sleep(0)
        reply = await q.dispatch(Operation("act.1"), frozen, None)
        assert not reply.confirmed and not env.sent
        with pytest.raises(asyncio.CancelledError):
            await partial
        assert all(port.read().status == "truncated" for port in (p, q))
        assert not game.turns("p") and not game.turns("q")


async def test_close_wakes_every_waiter_and_does_not_step():
    env = Twins()
    with match(env) as game:
        p, q = map(game.seat, game.owners)
        partial = asyncio.create_task(submit(p))
        waiting = asyncio.create_task(q.wait_newer(q.read()))
        await asyncio.sleep(0)
        game.close()
        assert (await partial).code == "round_aborted"
        assert (await waiting).status == "truncated"
    assert not env.sent and env.closed == 1


async def test_missing_other_policy_cannot_deadlock_the_cohort():
    env = Twins()
    with match(env) as game:
        def factory(owner, port):
            if owner == "p":
                return first(owner, port)
            return Director(port, lambda _: Agenda((), "idle"))

        result = await asyncio.wait_for(game.run(factory, seconds=.05), 1.)
        assert result["p"].confirmed == 0 and not env.sent
        assert all(game.seat(k).read().status == "truncated" for k in game.owners)


@pytest.mark.parametrize("change", [
    lambda e, cols: cols[1].pop("p"),
    lambda e, cols: cols[4].update(q=None),
    lambda e, cols: cols[1].update(q=float("nan")),
    lambda e, cols: cols[0].update(r={}),
    lambda e, cols: cols[0].pop("q"),
    lambda e, cols: cols[4].update(q={"action_mask": [0, 0, 0]}),
    lambda e, cols: cols[0]["q"].update(action_mask=[1, 0, 1]),
    lambda e, cols: cols[3].update(p=0),
    lambda e, cols: cols[2].update(q=True),
    lambda e, cols: e.agents.append("p"),
])
async def test_invalid_final_column_cannot_publish_a_sibling_reward(change):
    class Fault(Twins):
        def step(self, actions):
            result = super().step(actions)
            change(self, result)
            return result

    env = Fault()
    with pytest.raises(ValueError):
        with match(env) as game:
            await asyncio.wait_for(game.run(first), 1.)
    assert env.closed == 1 and len(env.sent) == 1
    for name in game.owners:
        last = game.seat(name).read()
        assert last.status == "truncated" and last.facts == {"turn": False}
        with pytest.raises(RuntimeError):
            game.turns(name)


def test_nonparticipant_info_at_reset_closes_the_environment():
    class Fault(Twins):
        def reset(self, seed):
            observations, infos = super().reset(seed)
            return observations, {**infos, "unknown": {}}

    env = Fault()
    with pytest.raises(ValueError, match="owners"):
        with match(env):
            pass
    assert env.closed == 1


async def test_parallel_conformance_with_another_waiting_owner():
    env = Twins()
    with match(env) as game:
        p, q = map(game.seat, game.owners)
        other = asyncio.create_task(submit(p))
        checked = await check_environment(q, Operation("act.1"), invalid=Operation("act.3"),
                                          writes=lambda: len(env.sent),
                                          verify=lambda a, b, e: b.facts["reward"] == 2 and e.code == "stepped")
        assert checked.writes == 1 and (await other).confirmed


async def test_real_simultaneous_game_has_no_early_move_or_truncation_winner():
    rps = pytest.importorskip("pettingzoo.classic.rps_v2")
    with match(rps.parallel_env(max_cycles=3), project=lambda _, x: {"other": int(x)}) as game:
        scripts = {"player_0": iter((0, 2, 1)), "player_1": iter((1, 0, 2))}
        results = await game.run(lambda k, port: controller(port, lambda f: f"act.{next(scripts[k])}"))
        assert all(r.reason == "truncated" and r.outcome is None for r in results.values())
        for name, visible, reward in (("player_0", [3, 1, 0], -1), ("player_1", [3, 0, 2], 1)):
            turns = game.turns(name)
            assert [t.before.facts["other"] for t in turns] == visible
            assert [t.reward for t in turns] == [reward] * 3
            assert turns[-1].after.facts["score"] == 3 * reward


async def choose_first(frame):
    return frame.legal[0]


async def test_async_choosers_overlap_without_exposing_each_other():
    env = Twins()
    with match(env) as game:
        ready = {name: asyncio.Event() for name in game.owners}
        calls = []

        def policy(name):
            async def choose(frame):
                assert frame.owner == frame.facts["mine"] == name
                calls.append((name, frame.sequence))
                ready[name].set()
                for event in ready.values():
                    await event.wait()
                return frame.legal[0]

            return choose

        with pytest.raises(ValueError):
            await game.play_async({"p": choose_first})
        with pytest.raises(ValueError):
            await game.play_async(dict.fromkeys(ready, choose_first), seconds=True)
        final = await game.play_async({k: policy(k) for k in ready}, seconds=1)
        assert [f.outcome for f in final.values()] == ["lost", "won"]
        assert sorted(calls) == [("p", 1), ("q", 1), ("q", 2)]
        with pytest.raises(RuntimeError):
            await game.run(first)
    assert len(env.sent) == 2


async def test_timeout_even_when_a_policy_ignores_cancellation():
    async def late(frame):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return frame.legal[0]

    env = Twins()
    with match(env) as game:
        with pytest.raises(TimeoutError):
            await game.play_async({"p": choose_first, "q": late}, seconds=.025)
        assert not env.sent
        assert all(game.seat(k).read().status == "truncated" for k in game.owners)


@pytest.mark.parametrize("cause", ["child", "caller", "close", "invalid"])
async def test_async_aborts_the_whole_round_and_joins_peers(cause):
    env = Twins()
    with match(env) as game:
        waiting = asyncio.Event()
        cleaned = asyncio.Event()

        async def wait(frame):
            waiting.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaned.set()

        async def finish(frame):
            await waiting.wait()
            if cause == "invalid":
                return "act.0"  # blocked by q's info mask
            if cause == "child":
                raise asyncio.CancelledError
            return frame.legal[0]

        task = asyncio.create_task(game.play_async({"p": wait, "q": finish}, seconds=5))
        await asyncio.wait_for(waiting.wait(), 1.)
        if cause == "caller":
            task.cancel()
        if cause == "close":
            game.close()
        if cause == "invalid":
            with pytest.raises(ExceptionGroup) as failure:
                await asyncio.wait_for(task, 1.)
            assert isinstance(failure.value.exceptions[0], ValueError)
        else:
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 1.)
        assert not env.sent and cleaned.is_set()
        assert all(game.seat(k).read().status == "truncated" for k in game.owners)
    assert env.closed == 1
