"""A single bounded local reaction per new observation in an installed match policy."""
from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
import inspect
from typing import Callable, Protocol

from .errors import ActorError
from .skills import SkillRegistry, reserve_skill


@dataclass(frozen=True, slots=True)
class AdviceUsage:
    """Cumulative match counters. Completed work includes discarded answers."""
    requested: int = 0
    computed: int = 0
    accepted: int = 0
    abandoned: int = 0
    failures: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    ready_ms: int = 0
    inference_ms: int = 0

    def __post_init__(self):
        if (not all(type(v) is int and 0 <= v <= 2**53-1 for v in self.counters())
                or self.accepted > self.computed or self.computed > self.requested
                or self.abandoned > self.requested or self.cached_input_tokens > self.input_tokens):
            raise ValueError("Invalid cumulative advice counters")

    def counters(self):
        return (self.requested, self.computed, self.accepted, self.abandoned, self.failures,
                self.input_tokens, self.cached_input_tokens, self.output_tokens, self.ready_ms, self.inference_ms)

    @property
    def total_tokens(self):
        return self.input_tokens + self.output_tokens


class ReactionAdvisor(Protocol):
    """A match-scoped resource. Only close may block. No access to the session."""
    def prepare(self, remaining_tokens: int) -> None: ...
    def discard(self) -> None: ...
    def usage(self) -> AdviceUsage: ...
    async def close(self) -> None: ...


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
    advisor: ReactionAdvisor | None = None

    def __post_init__(self):
        if (type(self.skill_id) is not str or not self.skill_id or type(self.limit) is not int
                or not 1 <= self.limit <= 128 or not callable(self.decide)
                or inspect.iscoroutinefunction(self.decide)):
            raise ValueError("A reaction needs one installed Skill and a bounded local selector")
        if self.advisor is not None:
            for name in ("prepare", "discard", "usage", "close"):
                fn = getattr(self.advisor, name, None)
                if not callable(fn) or inspect.iscoroutinefunction(fn) != (name == "close"):
                    raise ValueError("Invalid reaction advisor lifecycle")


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
        self.usage = AdviceUsage()
        self.advisor = None

    def measure(self):
        if self.advisor is not None:
            usage = self.advisor.usage()
            if (type(usage) is not AdviceUsage or
                    any(n < old for n, old in zip(usage.counters(), self.usage.counters(), strict=True))):
                raise ActorError("reaction_usage_invalid", "Expected cumulative advisory usage")
            self.usage = usage
        return self.usage.total_tokens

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
            self.advisor = spec.advisor
        self.started = True

    def _collect(self):
        result = self.task.result()
        self.task = None
        self.completed += result.status == "succeeded"
        self.duration += result.duration_seconds
        self.commands += result.commands_sent
        if result.details.get("cleanup_reason") or result.details.get("execution_cleanup_reason"):
            raise ActorError("reaction_cleanup_failed", "Reaction failed to release its lease cleanly")

    def poll(self, episode, *, spare, remaining_tokens=0):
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
        if self.advisor is not None:
            self.advisor.prepare(max(0, remaining_tokens - self.measure()))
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
        # Revoke even a submitted task which has yet to start its Skill.
        self._lease = None
        try:
            if self.advisor is not None:
                self.advisor.discard()
        finally:
            if self.task is not None:
                await self.side.cancel()
                await self.task
                self._collect()

    async def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            try:
                await self.pause()
            finally:
                await self.stack.aclose()
        finally:
            if self.advisor is not None:
                try:
                    await self.advisor.close()
                finally:
                    self.measure()

    def report(self):
        return {"skill_id": self.spec.skill_id, "attempts": self.attempts, "completed": self.completed,
                "commands": self.commands, "during_work": self.overlap,
                **({"advice": asdict(self.usage)} if self.advisor is not None else {})} if self.spec else {}
