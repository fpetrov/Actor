"""Exercise the port contract without optional packages, then against real AEC games."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from actor_autonomy import Environment, Operation
from actor_autonomy.director import Agenda, Director
from actor_pettingzoo import Match, controller


class Exchange:
    """Two alternating selections followed by two final callbacks."""
    def __init__(self):
        self.sent = []
        self.closed = 0
        self.mask = [1, 0, 1]
        self.extra = {}
        self.space = SimpleNamespace(n=3, shape=(), start=0)

    def reset(self, seed):
        self.seed = seed
        self.agents = ["p", "q"]
        self.agent_selection = "p"

    def action_space(self, name):
        return self.space

    def last(self):
        final = len(self.sent) >= 2
        obs = {"private": self.agent_selection}
        if not final:
            obs["action_mask"] = self.mask
        amount = {"p": 7., "q": -7.}[self.agent_selection] if final else 0.
        return obs, amount, final, False, {"unprojected": 1, **self.extra}

    def step(self, action):
        self.sent.append(action)
        if action is None:
            self.agents.remove(self.agent_selection)
        self.agent_selection = "q" if self.agent_selection == "p" else "p"

    def close(self):
        self.closed += 1


def project(name, obs):
    assert name == obs["private"]
    return {"known": obs["private"]}


def match(env, project=project, max_steps=12):
    return Match(env, "episode", seed=6, project=project,
                 outcome=lambda a, score: "won" if score > 0 else "lost", max_steps=max_steps)


def first(name, port):
    return controller(port, lambda f: f.legal[0])


async def test_on_turn_only_private_delayed_feedback_and_cleanup():
    env = Exchange()
    with match(env) as game:
        p, q = map(game.seat, game.owners)
        assert isinstance(p, Environment)
        assert p.read().legal == ("act.0", "act.2") and p.read().facts == {
            "known": "p", "reward": 0., "score": 0., "turn": True}
        assert q.read().facts == {"turn": False} and not q.read().legal
        with pytest.raises(RuntimeError):
            game.turns("p")
        results = await game.run(first)
        assert {k: r.outcome for k, r in results.items()} == {"p": "won", "q": "lost"}
        assert all(r.jobs == r.confirmed == 1 for r in results.values())
        with pytest.raises(RuntimeError):
            await game.run(first)
    assert env.seed == 6 and env.sent == [0, 0, None, None] and env.closed == 1
    for name, reward in (("p", 7), ("q", -7)):
        turn, = game.turns(name)
        assert turn.reward == reward and turn.after.facts["score"] == reward
        assert turn.before.owner == turn.after.owner == name
        assert turn.after.status == "terminated" and not turn.after.legal
        assert turn.before.facts["known"] == name and "unprojected" not in turn.before.facts
    with pytest.raises(RuntimeError):
        with game:
            pass


async def test_no_replay_cross_seat_or_illegal_choice():
    env = Exchange()
    with match(env) as game:
        p, q = map(game.seat, game.owners)
        for op in [Operation("act.0", {"x": 1}), Operation("act.01"), Operation("act.3")]:
            with pytest.raises(ValueError):
                await p.dispatch(op, p.read(), None)
        action, a, b = Operation("act.2"), p.read(), q.read()
        for port, op, frame in [(p, action, b), (q, action, b), (p, Operation("act.1"), a),
                                (p, action, replace(a, sequence=93))]:
            assert not (await port.dispatch(op, frame, None)).confirmed
        receipts = await asyncio.gather(*(p.dispatch(action, a, None) for _ in range(4)))
        assert sum(r.confirmed for r in receipts) == 1 and env.sent == [2]
        assert (await q.wait_newer(b)).facts["known"] == "q"
        assert p.read().facts == {"turn": False}
        with pytest.raises(RuntimeError):
            await game.run(first)
    assert p.read().status == q.read().status == "truncated" and not game.turns("p")


@pytest.mark.parametrize("mask", [None, [], [0, 0, 0], [0, 1], [0, 2, 1], [0, 1, [0]], [1, "1", 1]])
def test_mask_must_be_binary_complete_and_nonempty(mask):
    env = Exchange()
    env.mask = mask
    with pytest.raises(ValueError, match="mask"):
        with match(env):
            pass
    assert env.closed == 1 and not env.sent


def test_fail_closed_on_ambiguous_mask_space_or_projection():
    env = Exchange()
    env.extra = {"action_mask": [0, 0, 1]}
    with pytest.raises(ValueError, match="Conflicting"):
        with match(env):
            pass
    env = Exchange()
    env.space.start = 1
    with pytest.raises(ValueError, match="Discrete"):
        with match(env):
            pass
    with pytest.raises(ValueError, match="exclude"):
        with match(Exchange(), lambda *_: {"score": 55}):
            pass


async def test_cutoff_never_fabricates_a_result_or_a_missing_reward():
    env = Exchange()
    with match(env, max_steps=1) as game:
        result = await game.run(first)
    assert env.sent == [0]
    assert all(r.reason == "truncated" and r.outcome is None for r in result.values())
    assert not game.turns("p") and not game.turns("q")


async def test_environment_failure_ends_all_observers_and_reaches_the_caller():
    class Fault(Exchange):
        def step(self, action):
            self.sent.append(action)
            self.agents.pop()

    env = Fault()
    with pytest.raises(ValueError, match="Roster"):
        with match(env) as game:
            await game.run(first)
    assert env.closed == 1 and env.sent == [0]
    assert all(game.seat(k).read().status == "truncated" for k in game.owners)
    with pytest.raises(RuntimeError):
        game.turns("p")


async def test_rejects_shared_directors_and_closes_on_cancellation():
    with match(Exchange()) as game, pytest.raises(ValueError, match="own port"):
        await game.run(lambda k, _: first(k, game.seat("p")))
    env = Exchange()
    with match(env) as game:
        idle = asyncio.Event()

        def rest(frame):
            idle.set()
            return Agenda((), "waiting")

        running = asyncio.create_task(game.run(lambda _, port: Director(port, rest)))
        await asyncio.wait_for(idle.wait(), 1.)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        assert all(game.seat(k).read().status == "truncated" for k in game.owners)
    assert env.closed == 1 and not env.sent


async def test_classic_tictactoe_masks_and_terminal_results():
    ttt = pytest.importorskip("pettingzoo.classic.tictactoe_v3")
    with match(ttt.env(), lambda _, obs: {"empty": int(obs["action_mask"].sum())}) as game:
        results = await game.run(first)
        assert [r.outcome for r in results.values()] == ["won", "lost"]
        order = sorted((t for k in game.owners for t in game.turns(k)), key=lambda t: -t.before.facts["empty"])
        assert [t.operation.name for t in order] == [f"act.{i}" for i in range(7)]
        assert [t.reward for t in order] == [0] * 5 + [-1, 1]
        assert all(len(t.before.legal) == t.before.facts["empty"] for t in order)
        assert sum(r.confirmed for r in results.values()) == 7


async def test_classic_simultaneous_gestures_remain_secret_until_the_next_cycle():
    rps = pytest.importorskip("pettingzoo.classic.rps_v2")
    with match(rps.env(max_cycles=3), lambda _, obs: {"other": int(obs)}) as game:
        scripts = {"player_0": iter((0, 2, 1)), "player_1": iter((1, 0, 2))}
        results = await game.run(lambda name, port: controller(port, lambda _: f"act.{next(scripts[name])}"))
        assert all(r.reason == "truncated" and r.outcome is None for r in results.values())
        for name, visible, reward in (("player_0", [3, 1, 0], -1), ("player_1", [3, 0, 2], 1)):
            turns = game.turns(name)
            assert [t.before.facts["other"] for t in turns] == visible
            assert [t.reward for t in turns] == [reward] * 3
            assert turns[-1].after.facts["score"] == 3 * reward


async def test_conformance_on_discrete_turns():
    from actor_autonomy.conformance import check_environment

    env = Exchange()
    with match(env) as game:
        tested = await check_environment(game.seat("p"), Operation("act.2"), invalid=Operation("act.01"),
                                         verify=lambda a, b, e: e.code == "stepped" and not b.facts["turn"],
                                         writes=lambda: len(env.sent))
        assert tested.writes == 1 and env.sent == [2]


async def test_conformance_on_classic_tictactoe():
    from actor_autonomy.conformance import check_environment

    ttt = pytest.importorskip("pettingzoo.classic.tictactoe_v3")
    with match(ttt.env(), lambda _, obs: {"empty": int(obs["action_mask"].sum())}) as game:
        seat = game.seat(game.owners[0])
        result = await check_environment(seat, Operation("act.4"), invalid=Operation("act.9"),
                                         verify=lambda a, b, e: a.facts["empty"] == 9 and not b.facts["turn"])
        assert result.writes is None and result.revisions > 0


async def test_async_policies_only_run_for_selected_owners_in_aec():
    env = Exchange()
    with match(env) as game:
        visits = []

        async def choose(frame):
            visits.append(frame.facts["known"])
            assert len(env.sent) + 1 == len(visits)
            await asyncio.sleep(0)
            return frame.legal[0]

        final = await game.play_async({name: choose for name in game.owners})
        assert visits == ["p", "q"] and final["p"].outcome == "won"
        assert final["q"].facts["score"] == -7 and env.sent == [0, 0, None, None]
