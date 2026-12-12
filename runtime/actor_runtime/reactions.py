"""A single bounded local reaction per new observation in an installed match policy."""
from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass
import inspect
from typing import Callable

from .errors import ActorError
from .skills import SkillRegistry, reserve_skill


@dataclass(frozen=True)
class Reaction:
    """A trusted game policy may propose arguments for exactly one installed Skill.

    The callback has the same read-only session access as policy.evaluate.
    This hook is synchronous and local. Never expose the session to a model.
    Returning None costs no decision. A submitted request consumes one even
    when the Skill later declines it.
    """

    skill_id: str
    decide: Callable[[object], dict | None]
    limit: int = 32

    def __post_init__(self):
        if (type(self.skill_id) is not str or not self.skill_id or type(self.limit) is not int
                or not 1 <= self.limit <= 128 or not callable(self.decide)
                or inspect.iscoroutinefunction(self.decide)):
            raise ValueError("A reaction needs one installed Skill and a bounded local selector")


class MatchReactions:
    """Retain the partition, never an active lease, across episode boundaries."""

    def __init__(self, scheduler):
        self.main = scheduler
        self.stack = AsyncExitStack()
        self.spec = self.side = self.catalog = self.task = None
        self._lease = None
        self.cursor = -1
        self.started = self.closed = False
        self.attempts = self.completed = self.commands = self.overlap = 0
        self.duration = 0.

    async def attach(self, spec):
        if inspect.iscoroutine(spec):
            spec.close()
        if (self.closed or spec is not None and not isinstance(spec, Reaction)
                or self.started and spec is not self.spec):
            raise ActorError("match_reaction_invalid", "Keep the same installed reaction for the match")
        if not self.started and spec is not None:
            source = self.main.registry
            self.catalog = SkillRegistry()
            for name, definition in source.definitions.items():
                if name != spec.skill_id:
                    self.catalog.register(definition)
            self.catalog.availability_filter = source.availability_filter
            lanes = await self.stack.enter_async_context(reserve_skill(self.main, spec.skill_id))
            self.side = lanes["reaction"]
            self.spec = spec
        self.started = True

    def _collect(self):
        result = self.task.result()
        self.task = None
        self.completed += result.status == "succeeded"
        self.duration += result.duration_seconds
        self.commands += result.commands_sent
        if result.details.get("cleanup_reason") or result.details.get("execution_cleanup_reason"):
            raise ActorError("reaction_cleanup_failed", "Reaction failed to release its lease cleanly")

    def poll(self, episode, *, spare):
        if self.task is not None and self.task.done():
            self._collect()
        if (not self.spec or self.closed or self.task or self.attempts >= self.spec.limit
                or episode.done() or spare <= 0):
            return False
        session = self.main.session
        cursor = session.world.last_sequence
        guard = self.main.execution_guard
        if cursor <= self.cursor or guard is None or not guard():
            return False
        self.cursor = cursor
        args = self.spec.decide(session)
        if args is None:
            return False
        if type(args) is not dict:
            if inspect.iscoroutine(args):
                args.close()
            raise ActorError("match_reaction_invalid", "Expected local Skill arguments")
        # A late task cannot acquire a lease after pause() or a phase change.
        active = self.main.working_skill_metadata()
        if active and self.main.registry.definition(active["skill_id"]).owned_command_capabilities:
            self.overlap += 1
        self.attempts += 1
        lease = self._lease = object()
        self.side.execution_guard = lambda: (
            not self.closed and self._lease is lease and not episode.done() and guard())
        self.task = asyncio.create_task(self.side.run(self.spec.skill_id, args))
        return True

    async def pause(self):
        if self.task is not None:
            # Revoke even a submitted task which has yet to start its Skill.
            self._lease = None
            await self.side.cancel()
            await self.task
            self._collect()

    async def close(self):
        self.closed = True
        try:
            await self.pause()
        finally:
            await self.stack.aclose()

    def report(self):
        return {"skill_id": self.spec.skill_id, "attempts": self.attempts, "completed": self.completed,
                "commands": self.commands, "during_work": self.overlap} if self.spec else {}
