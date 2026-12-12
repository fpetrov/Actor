"""Trusted adapter for synchronous, fixed-roster, discrete AEC environments.

No optional packages are imported here. Give each policy only its own port.
An accepted action and its eventual observed reward are separate records.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from math import isfinite
from numbers import Real
from operator import index

from actor_autonomy import Call, Effect, Environment, Frame, FrameStream, Invoke, Operation, Recipe, Scalar
from actor_autonomy.director import Activity, Agenda, Director, Goal

__all__ = ["Match", "Turn", "controller"]


@dataclass(frozen=True, slots=True)
class Turn:
    """One action and feedback at this same owner's next selection."""
    before: Frame
    operation: Operation
    after: Frame
    reward: float


def controller(port: Environment, choose: Callable[[Frame], str]) -> Director:
    """Turn a synchronous, owner-local discrete policy into a Director."""
    def opportunities(frame):
        if not frame.legal:
            return Agenda((), "off_turn")
        name = choose(frame)
        if type(name) is not str or name not in frame.legal:
            raise ValueError("A policy chose an illegal action")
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
            raise ValueError("Unsupported AEC operation or arguments")

    async def dispatch(self, operation, expected, progress):
        self.validate(operation)
        current = self.read()
        if expected != current or operation.name not in current.legal:
            return Effect(False, "out_of_turn", current.sequence)
        self._send(current, operation)
        return Effect(True, "stepped", self.read().sequence)


class Match:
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

    def __enter__(self):
        if self._opened or self._closed:
            raise RuntimeError("Create a new match for each episode")
        self._opened = True
        try:
            self._env.reset(seed=self._seed)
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
            self._advance()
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

    def _send(self, frame, operation):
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
            if not isinstance(reward, Real) or not isfinite(reward):
                raise ValueError("Expected finite rewards")
            score = self._scores[owner] + float(reward)
            self._scores[owner] = score
            if type(terminated) is not bool or type(truncated) is not bool:
                raise ValueError("Expected boolean end flags")
            cutoff = not (truncated or terminated) and self._steps >= self._limit
            status = "truncated" if truncated or cutoff else "terminated" if terminated else "playing"
            live = status == "playing"
            legal = _legal(self._actions[owner], obs, info) if live else ()
            facts = {"turn": live, "reward": float(reward), "score": score}
            if live:
                projection = self._project(owner, obs)
                if not isinstance(projection, Mapping) or facts.keys() & projection.keys():
                    raise ValueError("A projection must exclude turn, reward and score")
                facts.update(projection)
            result = self._outcome(owner, score) if status == "terminated" else None
            view = self._views[owner]
            frame = replace(view.read(), sequence=view.read().sequence + 1, facts=facts,
                            legal=legal, status=status, outcome=result)
            view.publish(frame)
            if owner in self._pending:
                before, action = self._pending.pop(owner)
                self._history[owner].append(Turn(before, action, frame, float(reward)))
            if cutoff:
                self._stop()
                return
            if live:
                return
            self._env.step(None)
            self._active.remove(owner)

    def _stop(self):
        self._active.clear()
        for view in self._views.values():
            last = view.read()
            if last.status == "playing":
                view.publish(replace(last, status="truncated", sequence=last.sequence + 1,
                                     facts={"turn": False}, legal=()))

    async def run(self, factory: Callable[[str, Environment], Director], *,
                  seconds: float = 30., limit: int = 4096) -> dict[str, Activity]:
        if not self._opened or self._closed or self._started or self._steps:
            raise RuntimeError("Run only once inside a fresh match")
        self._started = True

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

    def close(self):
        if not self._closed:
            self._closed = True
            self._stop()
            self._env.close()

    def __exit__(self, *exc):
        self.close()
