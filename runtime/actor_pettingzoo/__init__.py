"""Trusted adapters for synchronous, fixed-roster, discrete PettingZoo environments.

No optional packages are imported here. Give each policy only its own port.
An accepted action and its eventual observed reward are separate records.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from math import isfinite
from numbers import Real
from operator import index

from actor_autonomy import Call, Effect, Environment, Frame, FrameStream, Invoke, Operation, Recipe, Scalar
from actor_autonomy.director import Activity, Agenda, Director, Goal

__all__ = ["Match", "ParallelMatch", "Turn", "controller"]


@dataclass(frozen=True, slots=True)
class Turn:
    """One action and its feedback from the same owner's subsequent observation."""
    before: Frame
    operation: Operation
    after: Frame
    reward: float


def _choice(frame, name):
    if type(name) is not str or name not in frame.legal:
        raise ValueError("A policy chose an illegal action")
    return name


def controller(port: Environment, choose: Callable[[Frame], str]) -> Director:
    """Turn a synchronous, owner-local discrete policy into a Director."""
    def opportunities(frame):
        if not frame.legal:
            return Agenda((), "off_turn")
        name = _choice(frame, choose(frame))
        recipe = Recipe(name=name, steps=(Call(action=Invoke(name=name)),))
        return Agenda((Goal(recipe, 1.),), "turn")

    return Director(port, opportunities)


def _actions(space):
    try:
        size, start = index(space.n), index(space.start)
    except (AttributeError, TypeError) as error:
        raise ValueError("Use a zero-based Discrete action space") from error
    if space.shape != () or start != 0 or not 1 <= size <= 128:
        raise ValueError("Use a zero-based Discrete space with 1 to 128 choices")
    return tuple(f"act.{i}" for i in range(size))


def _legal(actions, observation, info):
    if not isinstance(info, Mapping):
        raise ValueError("Expected an info mapping for a live participant")
    mask = None
    for data in (observation, info):
        if not isinstance(data, Mapping) or "action_mask" not in data:
            continue
        current = data["action_mask"]
        if hasattr(current, "tolist"):
            current = current.tolist()
        if (not isinstance(current, (tuple, list)) or len(current) != len(actions)
                or any(type(x) not in (int, bool, float) or x not in (0, 1) for x in current)
                or not any(current)):
            raise ValueError("Invalid action mask for a live participant")
        if mask is not None and mask != tuple(current):
            raise ValueError("Conflicting action masks")
        mask = tuple(current)
    return actions if mask is None else tuple(k for k, valid in zip(actions, mask) if valid)


class _Seat:
    def __init__(self, stream, actions, send):
        self.read, self.wait_newer = stream.read, stream.wait_newer
        self._actions = actions
        self._send = send

    def validate(self, operation):
        if (not isinstance(operation, Operation) or operation.name not in self._actions
                or operation.arguments):
            raise ValueError("Unsupported discrete operation or arguments")

    async def dispatch(self, operation, expected, progress):
        self.validate(operation)
        current = self.read()
        if expected != current or operation.name not in current.legal:
            return Effect(False, "out_of_turn", current.sequence)
        return await self._send(current, operation)


class _Episode:
    """Own one episode and close its environment even on projection errors.

    Host steps must be fast and synchronous. A hanging third-party simulation
    requires process isolation. Keep control of the environment in this object.
    """
    def __init__(self, env, episode: str, *, seed: int,
                 project: Callable[[str, object], Mapping[str, Scalar]],
                 outcome: Callable[[str, float], str], max_steps: int = 4096):
        if (type(max_steps) is not int or not 1 <= max_steps <= 65536
                or type(seed) is not int or not 0 <= seed < 2**32):
            raise ValueError("Invalid step limit or seed")
        self._env, self._episode, self._seed = env, episode, seed
        self._project, self._outcome = project, outcome
        self._limit, self._steps = max_steps, 0
        self._opened = self._started = self._closed = False
        self._error = None
        self._views = {}
        self._ports = {}
        self._actions = {}
        self._active = set()
        self._scores = {}
        self._pending = {}
        self._history = {}
        self._workers = {}

    def __enter__(self):
        if self._opened or self._closed:
            raise RuntimeError("Create a new match for each episode")
        self._opened = True
        try:
            initial_data = self._env.reset(seed=self._seed)
            roster = tuple(self._env.agents)
            if (not 1 <= len(roster) <= 64 or any(type(a) is not str for a in roster)
                    or len(roster) != len(set(roster))):
                raise ValueError("Expected a fixed roster of 1 to 64 distinct string IDs")
            self._active = set(roster)
            for owner in roster:
                initial = Frame(owner, self._episode, "play", 0, {"turn": False}, ())
                view = self._views[owner] = FrameStream(initial)
                actions = self._actions[owner] = _actions(self._env.action_space(owner))
                self._ports[owner] = _Seat(view, actions, self._send)
                self._scores[owner] = 0.
                self._history[owner] = []
            self._start(initial_data)
        except BaseException:
            self.close()
            raise
        return self

    @property
    def owners(self) -> tuple[str, ...]:
        return tuple(self._ports)

    def seat(self, owner: str) -> Environment:
        return self._ports[owner]

    def turns(self, owner: str) -> tuple[Turn, ...]:
        """Evaluator-only. Pending actions on external cutoffs lack feedback."""
        if self._active or self._error is not None:
            raise RuntimeError("No history while running or after an environment fault")
        return tuple(self._history[owner])

    def _frame(self, owner, obs, reward, terminated, truncated, info):
        if isinstance(reward, bool) or not isinstance(reward, Real) or not isfinite(reward):
            raise ValueError("Expected finite rewards")
        score = self._scores[owner] + float(reward)
        if type(terminated) is not bool or type(truncated) is not bool:
            raise ValueError("Expected boolean end flags")
        status = "truncated" if truncated else "terminated" if terminated else "playing"
        live = status == "playing"
        legal = _legal(self._actions[owner], obs, info) if live else ()
        facts = {"turn": live, "reward": float(reward), "score": score}
        if live:
            projection = self._project(owner, obs)
            if not isinstance(projection, Mapping) or facts.keys() & projection.keys():
                raise ValueError("A projection must exclude turn, reward and score")
            facts.update(projection)
        result = self._outcome(owner, score) if status == "terminated" else None
        before = self._views[owner].read()
        return replace(before, sequence=before.sequence + 1, facts=facts, legal=legal, status=status, outcome=result)

    def _stop(self):
        self._active.clear()
        for view in self._views.values():
            last = view.read()
            if last.status == "playing":
                view.publish(replace(last, status="truncated", sequence=last.sequence + 1,
                                     facts={"turn": False}, legal=()))

    def _begin(self):
        if not self._opened or self._closed or self._started or self._steps or self._pending:
            raise RuntimeError("Run only once inside a fresh match")
        self._started = True

    async def play_async(self, policies: Mapping[str, Callable[[Frame], Awaitable[str]]], *,
                         seconds: float = 30.) -> dict[str, Frame]:
        """Await one owner-local choice per playable observation without a job queue.

        Use cancellable policies. The shared wall deadline and action limit
        cover the episode. A timeout raises TimeoutError and stops every seat.
        """
        if (not isinstance(policies, Mapping) or policies.keys() != self._ports.keys()
                or not all(callable(policy) for policy in policies.values())
                or type(seconds) not in (int, float) or not 0 < seconds <= 86400):
            raise ValueError("Supply one async policy per participant and a bounded deadline")
        self._begin()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds

        def check_deadline():
            if asyncio.current_task().cancelling() or loop.time() >= deadline:
                raise asyncio.CancelledError

        async def drive(port, choose):
            try:
                await asyncio.sleep(0)  # register all peers even under eager task execution
                while (before := port.read()).status == "playing":
                    check_deadline()
                    if not before.legal:
                        await port.wait_newer(before)
                        continue
                    answer = await choose(before)
                    # A policy can swallow cancellation, or block the loop
                    # long enough to resolve before a pending timer callback.
                    check_deadline()
                    operation = Operation(_choice(before, answer))
                    effect = await port.dispatch(operation, before, None)
                    if not effect.confirmed and port.read().status == "playing":
                        raise RuntimeError("A policy lost control of its own seat")
                    await asyncio.sleep(0)  # yield even in a single-owner game
                return before
            except asyncio.CancelledError:
                # TaskGroup does not cancel siblings on child cancellation.
                self._cancel_workers()
                raise

        try:
            async with asyncio.timeout_at(deadline), asyncio.TaskGroup() as group:
                for name, port in self._ports.items():
                    self._workers[name] = group.create_task(drive(port, policies[name]))
            if loop.time() >= deadline:
                raise TimeoutError
            return {name: task.result() for name, task in self._workers.items()}
        finally:
            self._workers.clear()
            self._stop()

    async def run(self, factory: Callable[[str, Environment], Director], *,
                  seconds: float = 30., limit: int = 4096) -> dict[str, Activity]:
        self._begin()

        async def drive(port, director):
            try:
                return await director.run(seconds=seconds, limit=limit)
            finally:
                if port.read().status == "playing":
                    self._stop()

        try:
            directors = {name: factory(name, port) for name, port in self._ports.items()}
            if any(not isinstance(d, Director) or d.env is not self._ports[name]
                   for name, d in directors.items()):
                raise ValueError("Give each director its own port")
            async with asyncio.TaskGroup() as group:
                tasks = {name: group.create_task(drive(self._ports[name], d))
                         for name, d in directors.items()}
            if self._error is not None:
                raise self._error
            return {k: t.result() for k, t in tasks.items()}
        finally:
            self._stop()

    def _cancel_workers(self):
        for task in self._workers.values():
            if not task.done() and not task.cancelling():
                task.cancel()

    def close(self):
        if not self._closed:
            self._closed = True
            self._stop()
            self._cancel_workers()
            self._env.close()

    def __exit__(self, *exc):
        self.close()


class Match(_Episode):
    """Play one synchronous Agent Environment Cycle game, one selected seat at a time."""
    def _start(self, reset_result):
        self._advance()

    async def _send(self, frame, operation):
        try:
            owner = frame.owner
            if (self._closed or owner not in self._active or self._env.agent_selection != owner
                    or self._views[owner].read() != frame or operation.name not in frame.legal):
                raise RuntimeError("AEC selection changed externally")
            self._env.step(self._actions[owner].index(operation.name))
            self._steps += 1
            self._pending[owner] = (frame, operation)
            self._views[owner].publish(replace(frame, sequence=frame.sequence + 1,
                                               facts={"turn": False}, legal=()))
            self._advance()
            return Effect(True, "stepped", self._views[owner].read().sequence)
        except Exception as error:
            # JobQueue contains dispatch exceptions. Also surface the original
            # environment fault to the evaluator, and wake all other seats.
            self._error = error
            self._stop()
            raise

    def _advance(self):
        while True:
            roster = self._env.agents
            if len(roster) != len(self._active) or set(roster) != self._active:
                raise ValueError("Roster changed without a final step")
            if not self._active:
                return
            owner = self._env.agent_selection
            if owner not in self._active:
                raise ValueError("Selected participant is missing")
            obs, reward, terminated, truncated, info = self._env.last()
            cutoff = terminated is False and truncated is False and self._steps >= self._limit
            frame = self._frame(owner, obs, reward, terminated, True if cutoff else truncated, info)
            self._scores[owner] = frame.facts["score"]
            self._views[owner].publish(frame)
            if owner in self._pending:
                before, action = self._pending.pop(owner)
                self._history[owner].append(Turn(before, action, frame, float(reward)))
            if cutoff:
                self._stop()
                return
            if frame.status == "playing":
                return
            self._env.step(None)
            self._active.remove(owner)


def _columns(data, required, allowed):
    if not isinstance(data, Mapping) or not required <= data.keys() <= allowed:
        raise ValueError("Wrong owners in parallel feedback")


class ParallelMatch(_Episode):
    """Collect the current seats' private actions and advance the game once per round.

    No effect is confirmed until every projection for the resulting round is
    ready. Cancelling an uncommitted submission truncates the whole match.
    The step limit counts joint steps, including one action per live seat.
    """

    def _start(self, reset_result):
        observations, infos = reset_result
        _columns(observations, self._active, self._active)
        _columns(infos, self._active, self._active)
        for owner in self.owners:
            self._views[owner].publish(self._frame(owner, observations[owner], 0., False, False, infos[owner]))

    def _roster(self, expected):
        if len(self._env.agents) != len(expected) or set(self._env.agents) != expected:
            raise ValueError("Parallel roster disagrees with end flags")

    async def _send(self, frame, operation):
        owner = frame.owner
        if owner in self._pending:
            return Effect(False, "already_submitted", frame.sequence)
        future = asyncio.get_running_loop().create_future()
        self._pending[owner] = operation, future
        try:
            if self._pending.keys() == self._active:
                # Cancelling a suspended task cancels its Future before
                # the task's cleanup resumes. Do not use that stale action.
                if any(waiter.cancelled() for _, waiter in self._pending.values()):
                    self._stop()
                else:
                    self._commit()
            return await future
        except asyncio.CancelledError:
            if owner in self._pending and self._pending[owner][1] is future:
                self._stop()
            raise
        except Exception as error:
            self._error = error
            self._stop()
            raise

    def _commit(self):
        self._roster(self._active)
        # Input order is the original roster order, independent of arrival order.
        batch = {a: self._actions[a].index(self._pending[a][0].name) for a in self.owners if a in self._active}
        observations, rewards, ended, truncated, infos = self._env.step(batch)
        self._steps += 1
        for data in (rewards, ended, truncated):
            _columns(data, self._active, self._active)
        if any(type(flag) is not bool for flags in (ended, truncated) for flag in flags.values()):
            raise ValueError("Expected boolean end flags")
        live = {a for a in self._active if not (ended[a] or truncated[a])}
        self._roster(live)
        for data in (observations, infos):
            _columns(data, live, self._active)
        cutoff = self._steps >= self._limit
        # Synchronous validation precedes all publication. No sibling gets
        # the round's reward or observation if one column is malformed.
        frames = {}
        for a in self.owners:
            if a in self._active:
                frames[a] = self._frame(a, observations.get(a), rewards[a], ended[a],
                                        truncated[a] or (cutoff and a in live), infos.get(a))
        self._active = set() if cutoff else live
        for owner, after in frames.items():
            action, future = self._pending.pop(owner)
            view = self._views[owner]
            reward = after.facts["reward"]
            self._history[owner].append(Turn(view.read(), action, after, reward))
            self._scores[owner] = after.facts["score"]
            view.publish(after)
            future.set_result(Effect(True, "stepped", after.sequence))

    def _stop(self):
        super()._stop()
        for owner, (_, future) in self._pending.items():
            if not future.done():
                future.set_result(Effect(False, "round_aborted", self._views[owner].read().sequence))
        self._pending.clear()
