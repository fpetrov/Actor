"""Typed Runtime procedures over negotiated capabilities; no game or Brain ontology."""
from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from importlib import metadata
import inspect
import json
import logging
import math
import re
import time
from typing import Callable, Literal, TypeVar
import weakref

from google.protobuf.message import Message
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from actor.core.v1 import actor_pb2 as core
from .errors import ActorError
from .extensions import type_url
from .session import RuntimeSession
from .world import CachedPayload
from .inbox import EventInbox
from .privacy import DataPolicy, public_projection

LOG = logging.getLogger("actor_runtime")
T = TypeVar("T", bound=Message)
SkillStatus = Literal["succeeded", "failed", "cancelled", "timed_out"]


class SkillModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, frozen=True)


class SkillResult(SkillModel):
    skill_id: str
    skill_version: str = ""
    status: SkillStatus
    reason: str = ""
    output: dict = Field(default_factory=dict)
    duration_seconds: float = Field(default=0, ge=0)
    commands_sent: int = Field(default=0, ge=0)
    details: dict = Field(default_factory=dict)
    data_policy: DataPolicy = "public"
    expires_at_unix_ms: int = 0

    def public(self):
        return public_projection(self)


class SkillError(ActorError):
    """Machine-readable failure; exception text never supplies semantic decisions."""


class SkillTimeout(SkillError):
    """A bounded asynchronous precondition/event wait reached its deadline."""


@dataclass(frozen=True)
class CapabilityRequirement:
    capability_id: str
    message_type: type[Message]
    kind: Literal["observation", "command", "event"]
    max_age_seconds: float | None = None


class ActorSkill:
    def preflight(self, context: SkillContext, arguments: BaseModel) -> None:
        """Optional synchronous, read-only game-specific preconditions."""

    async def execute(self, context: SkillContext, arguments: BaseModel) -> BaseModel:
        raise NotImplementedError

    async def cleanup(self, context: SkillContext) -> None:
        """Always called after execution rights are revoked, including cancellation."""


@dataclass(frozen=True)
class SkillDefinition:
    skill_id: str
    version: str
    description: str
    input_model: type[BaseModel]
    result_model: type[BaseModel]
    factory: Callable[[], ActorSkill]
    required_capabilities: tuple[CapabilityRequirement, ...] = ()
    owned_command_capabilities: tuple[str, ...] = ()
    timeout_seconds: float = 60
    cleanup_timeout_seconds: float = 1
    result_policy: DataPolicy = "public"
    context_fields: tuple[str, ...] = ()
    availability: Callable[[SkillContext], bool] | None = None


class SkillRegistry:
    def __init__(self):
        self.definitions: dict[str, SkillDefinition] = {}
        self.availability_filter = None

    @classmethod
    def discover(cls, entry_points=None) -> SkillRegistry:
        registry = cls()
        points = metadata.entry_points(group="actor.skills") if entry_points is None else entry_points
        for point in sorted(points, key=lambda item: item.name):
            try:
                factory = point.load()
                if inspect.iscoroutinefunction(factory):
                    raise SkillError("skill_plugin_invalid", "Skill package factory must be synchronous")
                for definition in factory():
                    registry.register(definition)
            except SkillError:
                raise
            except Exception as error:
                raise SkillError("skill_plugin_invalid", "Installed skill plugin could not load",
                                 {"plugin": point.name, "exception_type": type(error).__name__}) from error
        return registry

    def register(self, definition: SkillDefinition):
        if not isinstance(definition, SkillDefinition):
            raise SkillError("skill_definition_invalid", "Plugin must supply SkillDefinition instances")
        if definition.result_policy not in ("public", "session_only", "sensitive"):
            raise SkillError("skill_definition_invalid", "Unknown result retention policy")
        if definition.availability is not None and (not callable(definition.availability) or
                inspect.iscoroutinefunction(definition.availability)):
            raise SkillError("skill_definition_invalid", "Availability must be a synchronous read-only predicate")
        if not set(definition.context_fields) <= set(getattr(definition.input_model, "model_fields", {})):
            raise SkillError("skill_definition_invalid", "Context metadata must select declared input fields")
        if definition.skill_id in self.definitions:
            previous = self.definitions[definition.skill_id]
            code = "duplicate_skill" if previous.version == definition.version else "skill_version_conflict"
            raise SkillError(code, "A skill ID must be registered once", {"skill_id": definition.skill_id})
        if (not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,127}", definition.skill_id) or
                not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", definition.version) or
                not definition.description or len(definition.description) > 2000 or not callable(definition.factory) or
                inspect.iscoroutinefunction(definition.factory)):
            raise SkillError("skill_definition_invalid", "Invalid skill identity/version/description/factory")
        for model in (definition.input_model, definition.result_model):
            if (not isinstance(model, type) or not issubclass(model, BaseModel) or
                    model.model_config.get("strict") is not True or model.model_config.get("extra") != "forbid" or
                    model.model_config.get("allow_inf_nan") is not False):
                raise SkillError("skill_schema_invalid", "Skill models require strict, finite, extra-forbid validation")
            try:
                schema = model.model_json_schema()
                if schema.get("type") != "object":
                    raise ValueError("Object model required")
                json.dumps(schema, allow_nan=False)
            except Exception as error:
                raise SkillError("skill_schema_invalid", "Skill model cannot produce an object JSON Schema") from error
        ids = set()
        for requirement in definition.required_capabilities:
            if (not isinstance(requirement, CapabilityRequirement) or not requirement.capability_id or
                    requirement.capability_id in ids or requirement.kind not in ("observation", "command", "event") or
                    not isinstance(requirement.message_type, type) or not issubclass(requirement.message_type, Message)):
                raise SkillError("skill_definition_invalid", "Invalid or duplicate capability requirement")
            ids.add(requirement.capability_id)
            if requirement.max_age_seconds is not None and (
                requirement.kind != "observation" or not math.isfinite(requirement.max_age_seconds) or requirement.max_age_seconds <= 0
            ):
                raise SkillError("skill_definition_invalid", "Freshness applies only to observations and must be positive")
        commands = {item.capability_id for item in definition.required_capabilities if item.kind == "command"}
        if (len(set(definition.owned_command_capabilities)) != len(definition.owned_command_capabilities) or
                not set(definition.owned_command_capabilities) <= commands):
            raise SkillError("skill_definition_invalid", "Owned commands must be unique declared command requirements")
        if any(not math.isfinite(value) or value <= 0 or value > 3600
               for value in (definition.timeout_seconds, definition.cleanup_timeout_seconds)):
            raise SkillError("skill_definition_invalid", "Skill lifecycle deadlines must be finite and bounded")
        self.definitions[definition.skill_id] = definition

    def definition(self, skill_id: str) -> SkillDefinition:
        try:
            return self.definitions[skill_id]
        except KeyError as error:
            raise SkillError("unknown_skill", "Requested skill is not installed", {"skill_id": skill_id}) from error

    def create(self, skill_id: str) -> ActorSkill:
        definition = self.definition(skill_id)
        skill = definition.factory()
        if not isinstance(skill, ActorSkill):
            if inspect.iscoroutine(skill): skill.close()
            raise SkillError("skill_plugin_invalid", "Skill factory returned an invalid implementation")
        if (not inspect.iscoroutinefunction(skill.execute) or not inspect.iscoroutinefunction(skill.cleanup) or
                inspect.iscoroutinefunction(skill.preflight)):
            raise SkillError("skill_plugin_invalid", "Skills need async execute/cleanup and synchronous preflight")
        if definition.owned_command_capabilities and type(skill).cleanup is ActorSkill.cleanup:
            raise SkillError("skill_cleanup_missing", "A skill owning commands must implement explicit cleanup")
        return skill

    @staticmethod
    def _compatible(session: RuntimeSession, definition: SkillDefinition):
        if not session.ready.is_set() or session.closed.is_set() or session.mailbox.closed:
            raise SkillError("session_disconnected", "A negotiated live session is required")
        for requirement in definition.required_capabilities:
            capability = session.capabilities.get(requirement.capability_id)
            kind = {"observation": core.CAPABILITY_KIND_OBSERVATION,
                    "command": core.CAPABILITY_KIND_COMMAND, "event": core.CAPABILITY_KIND_EVENT}[requirement.kind]
            if capability is None or capability.kind != kind:
                raise SkillError("required_capability_missing", "Required capability is unavailable",
                                 {"capability_id": requirement.capability_id})
            expected = capability.input_type_url if requirement.kind == "command" else capability.output_type_url
            if expected != type_url(requirement.message_type) or capability.extension_id not in session.negotiated.available:
                raise SkillError("required_capability_incompatible", "Capability type/extension is not decoded",
                                 {"capability_id": requirement.capability_id})

    def catalog(self, session: RuntimeSession) -> list[dict]:
        result = []
        for skill_id, definition in sorted(self.definitions.items()):
            try:
                self._compatible(session, definition)
                self._available(session, definition)
                self._policy_available(session, definition)
            except SkillError:
                continue
            result.append({"id": skill_id, "version": definition.version, "description": definition.description,
                "input_schema": definition.input_model.model_json_schema(),
                "result_schema": definition.result_model.model_json_schema(),
                "required_capabilities": [item.capability_id for item in definition.required_capabilities],
                "owned_command_capabilities": list(definition.owned_command_capabilities),
                "timeout_seconds": definition.timeout_seconds})
        return result

    def _policy_available(self, session, definition):
        if self.availability_filter is not None:
            try:
                allowed = self.availability_filter(session, definition)
                if inspect.iscoroutine(allowed): allowed.close()
                if allowed is not True:
                    raise SkillError("skill_unavailable", "Execution policy does not permit this Skill now")
            except SkillError:
                raise
            except Exception as error:
                raise SkillError("skill_unavailable", "Execution policy could not establish availability") from error

    @staticmethod
    def _available(session, definition):
        if definition.availability is None:
            return
        try:
            available = definition.availability(SkillContext(session, definition, _Lease()))
            if inspect.iscoroutine(available):
                available.close()
            if available is not True:
                raise SkillError("skill_unavailable", "Skill is unavailable in the current permitted state")
        except SkillError:
            raise
        except Exception as error:
            raise SkillError("skill_unavailable", "Skill availability could not be established") from error

    def validate_call(self, session: RuntimeSession, skill_id: str, arguments: dict) -> BaseModel:
        definition = self.definition(skill_id)
        self._compatible(session, definition)
        self._available(session, definition)
        self._policy_available(session, definition)
        try:
            if not isinstance(arguments, dict):
                raise TypeError("Arguments must be an object")
            typed = definition.input_model.model_validate(arguments, strict=True)
            json.dumps(typed.model_dump(mode="json"), allow_nan=False)
            return typed
        except (ValidationError, TypeError, ValueError) as error:
            details = {"skill_id": skill_id}
            if isinstance(error, ValidationError):
                details["validation"] = json.dumps(error.errors(include_input=False, include_url=False), default=str)[:2000]
            raise SkillError("invalid_arguments", "Skill arguments do not match the typed input schema", details) from error


@dataclass
class _Lease:
    active: bool = False
    cleanup_task: asyncio.Task | None = None
    commands_sent: int = 0
    cancellation: asyncio.Event = field(default_factory=asyncio.Event)
    cancellation_reason: str = "cancelled"
    cancellation_details: dict = field(default_factory=dict)
    private_until_unix_ms: int = 0
    command_guard: Callable[[], bool] | None = None
    deadline: float = math.inf


_FOREGROUND: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


class SkillContext:
    """A revocable capability view. Skills receive no raw transport or mutable world cache."""
    def __init__(self, session: RuntimeSession, definition: SkillDefinition, lease: _Lease,
                 clock: Callable[[], float] = time.monotonic):
        self._session, self._definition, self._lease, self._clock = session, definition, lease, clock
        self._requirements = {item.capability_id: item for item in definition.required_capabilities}
        self._command_ids: deque[int] = deque(maxlen=64)

    @property
    def actor_id(self) -> str:
        return self._session.world.self_actor_id

    @property
    def game_id(self) -> str:
        """Negotiated identity for game-specific availability on shared capabilities."""
        return self._session.manifest.game_id

    @property
    def game_version(self) -> str:
        return self._session.manifest.game_version

    def now(self) -> float:
        return self._clock()

    def register_known_secret(self, value: str, *, expires_at_unix_ms=None):
        self._session.register_known_secret(value, expires_at_unix_ms=expires_at_unix_ms)
        if expires_at_unix_ms:
            self.expire_result_at(expires_at_unix_ms)

    def expire_result_at(self, expires_at_unix_ms):
        if type(expires_at_unix_ms) is not int or expires_at_unix_ms <= 0:
            raise SkillError("invalid_expiry", "Working result expiry must be a positive Unix millisecond timestamp")
        old = self._lease.private_until_unix_ms
        self._lease.private_until_unix_ms = min(old, expires_at_unix_ms) if old else expires_at_unix_ms

    @property
    def cancelled(self) -> bool:
        return self._lease.cancellation.is_set()

    @property
    def has_working_knowledge(self):
        return getattr(self._session, "working_knowledge", None) is not None

    def remember_hypothesis(self, statement, confidence, evidence_refs):
        return self._remember_note("hypothesize", statement, confidence, evidence_refs)

    def remember_contradiction(self, statement, confidence, evidence_refs):
        return self._remember_note("contradict", statement, confidence, evidence_refs)

    def _remember_note(self, operation, statement, confidence, evidence_refs):
        self._live()
        if not self._lease.active or self.cancelled:
            raise SkillError("command_ownership_lost", "Working knowledge updates require an active Skill")
        if self._lease.command_guard is not None and self._lease.command_guard() is not True:
            raise SkillError("execution_boundary_changed", "The execution boundary changed before this working update")
        store = getattr(self._session, "working_knowledge", None)
        if store is None:
            raise SkillError("knowledge_unavailable", "This execution has no private working knowledge")
        try:
            return getattr(store, operation)(statement, confidence, evidence_refs)
        except ActorError as error:
            raise SkillError(error.code, error.message) from error

    def _live(self):
        if self._session.closed.is_set() or self._session.mailbox.closed:
            raise SkillError("session_disconnected", "Game session disconnected")
        if self._lease.active and self.now() >= self._lease.deadline:
            raise SkillTimeout("timeout", "Skill execution deadline expired")

    def _require(self, capability_id: str, message_type: type[Message], kind: str) -> CapabilityRequirement:
        requirement = self._requirements.get(capability_id)
        if requirement is None or requirement.kind != kind or type_url(requirement.message_type) != type_url(message_type):
            raise SkillError("capability_access_denied", "Skill did not declare this typed capability",
                             {"capability_id": capability_id})
        return requirement

    def observation_entry(self, capability_id: str, message_type: type[T], *, max_age_seconds: float | None = None) -> CachedPayload:
        self._live()
        requirement = self._require(capability_id, message_type, "observation")
        entry = self._session.world.latest_entry(message_type, capability_id=capability_id)
        if entry is None:
            raise SkillError("required_observation_missing", "Required observation is not available", {"capability_id": capability_id})
        maximum = requirement.max_age_seconds if max_age_seconds is None else max_age_seconds
        if maximum is not None and (not math.isfinite(maximum) or maximum <= 0):
            raise SkillError("invalid_freshness", "Observation age limit must be finite and positive")
        if requirement.max_age_seconds is not None and maximum is not None:
            maximum = min(maximum, requirement.max_age_seconds)
        if maximum is not None and self.now() - entry.received_at > maximum:
            raise SkillError("stale_world_state", "Required observation is stale", {"capability_id": capability_id})
        return entry

    def observation(self, capability_id: str, message_type: type[T], *, max_age_seconds: float | None = None) -> T:
        return self.observation_entry(capability_id, message_type, max_age_seconds=max_age_seconds).payload

    async def _wait_signal(self, operation, timeout_seconds: float, code: str):
        if (type(timeout_seconds) not in (float, int) or
                not 0 < timeout_seconds <= 3600):
            raise SkillError("invalid_duration", "Deadline must be positive and bounded")
        self._live()
        if not self._lease.active or self.cancelled:
            raise SkillError("command_ownership_lost", "Waiting requires an active Skill")
        pending = asyncio.create_task(operation())
        waiters = (pending, asyncio.create_task(self._session.closed.wait()),
                   asyncio.create_task(self._lease.cancellation.wait()))
        try:
            done, _ = await asyncio.wait(waiters, timeout=timeout_seconds, return_when=asyncio.FIRST_COMPLETED)
            self._live()
            if self.cancelled or not self._lease.active:
                raise asyncio.CancelledError
            if pending not in done:
                raise SkillTimeout(code, "The expected signal did not arrive before its deadline")
            return pending.result()
        finally:
            for task in waiters:
                task.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)

    async def wait_observation(self, capability_id: str, message_type: type[T], *,
                               after_sequence: int, timeout_seconds: float = 30) -> CachedPayload:
        """Wake on a newer snapshot of this owner and capability, including one already cached."""
        self._require(capability_id, message_type, "observation")
        if type(after_sequence) is not int or after_sequence < 0:
            raise SkillError("invalid_sequence", "Expected a nonnegative observation sequence")
        world = self._session.world

        def newer():
            entry = world.observations.get((self.actor_id, capability_id))
            return entry is not None and entry.sequence > after_sequence

        async def changed():
            async with world.changed:
                await world.changed.wait_for(newer)
                return self.observation_entry(capability_id, message_type)

        return await self._wait_signal(changed, timeout_seconds, "observation_timeout")

    async def wait_command(self, command_id: int, *, timeout_seconds: float = 5) -> core.CommandResult:
        """Return a detached dispatch receipt for this Skill. Verify gameplay effects separately."""
        if type(command_id) is not int or command_id not in self._command_ids:
            raise SkillError("command_access_denied", "Expected a recent command from this Skill")
        return await self._wait_signal(lambda: self._session._wait_receipt(command_id),
                                       timeout_seconds, "command_timeout")

    def events(self, capability_id: str, message_type: type[T], *, after_sequence: int = 0) -> list[CachedPayload]:
        self._live()
        self._require(capability_id, message_type, "event")
        result = []
        for event in self._session.world.events:
            if (event.capability_id == capability_id and event.entity_id == self.actor_id and event.sequence > after_sequence
                    and isinstance(event.payload, Message) and type_url(type(event.payload)) == type_url(message_type)):
                copy = message_type(); copy.CopyFrom(event.payload)
                result.append(CachedPayload(event.entity_id, event.capability_id, event.sequence, event.revision, copy, event.received_at))
        return result

    async def wait_event(self, capability_id: str, message_type: type[T], *, predicate=None,
                         timeout_seconds=30, consume=True, after_sequence=0) -> CachedPayload:
        self._require(capability_id, message_type, "event")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0 or timeout_seconds > 3600:
            raise SkillError("invalid_duration", "Event deadline must be finite and bounded")
        world = self._session.world
        inbox = world.inboxes.setdefault(capability_id, EventInbox())
        deadline = self.now() + timeout_seconds
        while True:
            self._live()
            if self.cancelled:
                raise asyncio.CancelledError
            entry = inbox.find(self.actor_id, message_type, predicate, consume=consume, after_sequence=after_sequence)
            if entry is not None:
                return entry
            remaining = deadline - self.now()
            if remaining <= 0:
                raise SkillTimeout("event_timeout", "Expected authoritative event did not arrive before its deadline",
                                   {"capability_id": capability_id})
            revision = inbox.revision
            async def changed():
                async with world.changed:
                    await world.changed.wait_for(lambda: inbox.revision != revision)
            waiters = [asyncio.create_task(changed()), asyncio.create_task(self._session.closed.wait()),
                       asyncio.create_task(self._lease.cancellation.wait())]
            try:
                done, _ = await asyncio.wait(waiters, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
                if not done:
                    raise SkillTimeout("event_timeout", "Expected authoritative event did not arrive before its deadline",
                                       {"capability_id": capability_id})
            finally:
                for task in waiters: task.cancel()
                await asyncio.gather(*waiters, return_exceptions=True)

    def command(self, capability_id: str, payload: Message, *, ttl_ms: int | None = None) -> int:
        self._require(capability_id, type(payload), "command")
        cleanup = self._lease.cleanup_task is asyncio.current_task()
        if (capability_id not in self._definition.owned_command_capabilities or
                (not self._lease.active and not cleanup) or (self.cancelled and not cleanup)):
            raise SkillError("command_ownership_lost", "Skill does not own this command capability")
        if not cleanup and self._lease.command_guard is not None and self._lease.command_guard() is not True:
            raise SkillError("execution_boundary_changed", "The execution boundary changed before this command")
        self._live()
        try:
            result = self._session.command(capability_id, payload, ttl_ms=ttl_ms)
        except ActorError as error:
            raise SkillError("session_disconnected" if error.code == "SessionUnavailable" else "command_failed",
                             "Typed command could not be issued", {"capability_id": capability_id, "code": error.code}) from error
        self._lease.commands_sent += 1
        self._command_ids.append(result)
        plan = self._session.executable_plan
        self._session.emit_trace("skill_command", command_id=result,
            skill_id=self._definition.skill_id, cleanup=cleanup,
            plan_id=plan.id if plan is not None else None,
            plan_step_index=plan.index if plan is not None else None)
        return result

    async def sleep(self, seconds: float):
        if not math.isfinite(seconds) or seconds < 0:
            raise SkillError("invalid_duration", "Sleep duration must be finite and nonnegative")
        self._live()
        if self.cancelled:
            raise asyncio.CancelledError
        sleepers = [asyncio.create_task(asyncio.sleep(seconds)), asyncio.create_task(self._session.closed.wait()),
                    asyncio.create_task(self._lease.cancellation.wait())]
        try:
            done, _ = await asyncio.wait(sleepers, return_when=asyncio.FIRST_COMPLETED)
            if self._session.closed.is_set():
                raise SkillError("session_disconnected", "Game session disconnected")
            if self.cancelled:
                raise asyncio.CancelledError
        finally:
            for task in sleepers: task.cancel()
            await asyncio.gather(*sleepers, return_exceptions=True)

    async def wait_until(self, predicate: Callable[[SkillContext], bool], *, timeout_seconds: float, interval_seconds: float = 0.05):
        if any(not math.isfinite(value) or value <= 0 for value in (timeout_seconds, interval_seconds)):
            raise SkillError("invalid_duration", "Condition deadlines/intervals must be finite and positive")
        deadline = self.now() + timeout_seconds
        while not predicate(self):
            if self.now() >= deadline:
                raise SkillError("condition_timeout", "World condition did not become true before its deadline")
            await self.sleep(min(interval_seconds, max(0, deadline - self.now())))


class SkillScheduler:
    def __init__(self, session: RuntimeSession, registry: SkillRegistry, *, clock: Callable[[], float] = time.monotonic):
        self.session, self.registry, self._clock = session, registry, clock
        self._task: asyncio.Task | None = None
        self._lease: _Lease | None = None
        self._history = deque(maxlen=64)
        self._lifecycle = deque(maxlen=256)
        self._active_id = ""
        self._active_arguments = {}
        self.execution_guard = None
        self._partition = None
        self._lane = {}

    def current_skill_metadata(self):
        return self.session.privacy.public(self.working_skill_metadata())

    def working_skill_metadata(self):
        """Authorized cognitive metadata; public diagnostics use a projection."""
        return (json.loads(json.dumps({"skill_id": self._active_id, "arguments": self._active_arguments}))
                if self._active_id else None)

    def report(self) -> dict:
        return self.session.privacy.public({"active_skill_id": self._active_id, "skills": list(self._history), "events": list(self._lifecycle),
                "skill_count": sum(item.get("started", False) for item in self._history),
                "failed_skill_count": sum(item["status"] != "succeeded" for item in self._history)})

    def _event(self, event: str, skill_id: str):
        identifier = self.session.privacy.activity_id(skill_id)
        self._lifecycle.append({"event": event, "skill_id": identifier, "at_monotonic": self._clock()})
        LOG.info("%s skill=%s", event, identifier)

    def _result(self, skill_id: str, status: SkillStatus, reason: str, *, version="", started=0.0,
                output=None, commands=0, details=None, did_start=False, data_policy="public", expires_at_unix_ms=0) -> SkillResult:
        result = SkillResult(skill_id=skill_id, skill_version=version, status=status, reason=reason,
            output=output or {}, duration_seconds=max(0, self._clock() - started) if did_start else 0.0,
            commands_sent=commands, details=details or {}, data_policy=data_policy, expires_at_unix_ms=expires_at_unix_ms)
        record = self.session.privacy.public(result); record["started"] = did_start
        self._history.append(record)
        return result

    async def run(self, skill_id: str, arguments: dict) -> SkillResult:
        try:
            owner = _FOREGROUND.get(self.session)
            if self._partition is not None and owner is not self._partition:
                raise SkillError("skill_lane_closed", "The owning group has finished")
            if self._partition is not None and (
                skill_id not in self._lane or self._lane[skill_id] is not self.registry.definition(skill_id)
            ):
                raise SkillError("skill_outside_lane", "Not one of this lane's installed Skills")
            typed = self.registry.validate_call(self.session, skill_id, arguments)
            definition = self.registry.definition(skill_id)
            if definition.result_policy != "public":
                self.session.privacy.mark_private()
            if self._task is not None and not self._task.done() or owner is not self._partition:
                raise SkillError("command_ownership_conflict", "A foreground skill already owns this session")
            lease = _Lease(command_guard=self.execution_guard)
            context = SkillContext(self.session, definition, lease, self._clock)
            for requirement in definition.required_capabilities:
                if requirement.kind == "observation":
                    context.observation_entry(requirement.capability_id, requirement.message_type)
            skill = self.registry.create(skill_id)
            skill.preflight(context, typed)
            self.registry._available(self.session, definition)
            self.registry._policy_available(self.session, definition)
            if self.execution_guard is not None and self.execution_guard() is not True:
                raise SkillError("execution_boundary_changed", "The execution boundary changed before lease acquisition")
        except SkillError as error:
            known = self.registry.definitions.get(skill_id)
            return self._result(skill_id, "failed", error.code, version=known.version if known else "", details=error.details,
                                data_policy=known.result_policy if known else "public")
        except Exception as error:
            return self._result(skill_id, "failed", "skill_precondition_failed", details={"exception_type": type(error).__name__})
        started = self._clock()
        lease.deadline = started + definition.timeout_seconds
        lease.active = True
        if self._partition is None:
            _FOREGROUND[self.session] = lease
        self._lease, self._active_id = lease, skill_id
        self._active_arguments = {key: typed.model_dump(mode="json")[key] for key in definition.context_fields}
        self._task = asyncio.create_task(self._perform(skill, definition, context, typed, lease, started))
        try:
            return await asyncio.shield(self._task)
        except asyncio.CancelledError:
            lease.cancellation.set()
            current = asyncio.current_task()
            if current is not None: current.uncancel()
            return await asyncio.shield(self._task)

    async def _perform(self, skill: ActorSkill, definition: SkillDefinition, context: SkillContext,
                       typed: BaseModel, lease: _Lease, started: float) -> SkillResult:
        self._event("SkillStarted", definition.skill_id)
        status, reason, output, details = "succeeded", "", {}, {}

        async def enter():
            # The lease was acquired on a previous turn. A revoked lease
            # still gets cleanup, but must never enter the plugin body.
            if lease.cancellation.is_set():
                raise asyncio.CancelledError
            context._live()
            if lease.command_guard is not None and lease.command_guard() is not True:
                raise SkillError("execution_boundary_changed", "The execution boundary changed before entry")
            value = await skill.execute(context, typed)
            context._live()
            return value

        execute = asyncio.create_task(enter())
        disconnected = asyncio.create_task(self.session.closed.wait())
        cancelled = asyncio.create_task(lease.cancellation.wait())
        waiters = (execute, disconnected, cancelled)
        try:
            done, _ = await asyncio.wait(waiters, timeout=max(0., lease.deadline - self._clock()),
                                         return_when=asyncio.FIRST_COMPLETED)
            if self.session.closed.is_set():
                raise SkillError("session_disconnected", "Game session disconnected during skill")
            if lease.cancellation.is_set():
                status, reason = "cancelled", lease.cancellation_reason
                details.update(lease.cancellation_details)
            elif execute not in done:
                status, reason = "timed_out", "timeout"
            else:
                value = await execute
                if not isinstance(value, definition.result_model):
                    raise SkillError("invalid_skill_result", "Implementation did not return its typed result model")
                output = definition.result_model.model_validate(value.model_dump(), strict=True).model_dump(mode="json")
                json.dumps(output, allow_nan=False)
        except asyncio.CancelledError:
            status, reason = "cancelled", lease.cancellation_reason
            details.update(lease.cancellation_details)
            current = asyncio.current_task()
            if current is not None: current.uncancel()
        except SkillTimeout as error:
            status, reason, details = "timed_out", error.code, error.details
        except SkillError as error:
            status, reason, details = "failed", error.code, error.details
        except Exception as error:
            status, reason, details = "failed", "skill_exception", {"exception_type": type(error).__name__}
        finally:
            lease.active = False
            lease.cancellation.set()
            for task in waiters:
                task.cancel()
            ended, pending = await asyncio.wait(waiters, timeout=definition.cleanup_timeout_seconds)
            for task in ended:
                if not task.cancelled(): task.exception()
            for task in pending:
                task.add_done_callback(lambda finished: None if finished.cancelled() else finished.exception())
            if pending: details["execution_cleanup_reason"] = "task_did_not_stop"
            cleanup = asyncio.create_task(skill.cleanup(context))
            lease.cleanup_task = cleanup
            try:
                await asyncio.wait_for(asyncio.shield(cleanup), timeout=definition.cleanup_timeout_seconds)
            except SkillError as error:
                details["cleanup_reason"] = error.code
                if status == "succeeded": status, reason = "failed", "cleanup_failed"
            except Exception as error:
                cleanup.cancel()
                cleanup.add_done_callback(lambda finished: None if finished.cancelled() else finished.exception())
                details["cleanup_reason"] = "cleanup_timeout" if isinstance(error, TimeoutError) else "cleanup_exception"
                if status == "succeeded": status, reason = "failed", "cleanup_failed"
            finally:
                lease.cleanup_task = None
                if _FOREGROUND.get(self.session) is lease: _FOREGROUND.pop(self.session, None)
                if self._lease is lease:
                    self._lease, self._active_id, self._active_arguments = None, "", {}
        self._event({"succeeded": "SkillSucceeded", "failed": "SkillFailed", "cancelled": "SkillCancelled", "timed_out": "SkillTimedOut"}[status], definition.skill_id)
        return self._result(definition.skill_id, status, reason, version=definition.version, started=started,
                            output=output, commands=lease.commands_sent, details=details, did_start=True,
                            data_policy=definition.result_policy, expires_at_unix_ms=lease.private_until_unix_ms)

    async def cancel(self, *, reason="cancelled", details=None):
        if reason not in ("cancelled", "preempted_by_event", "planned_reaction"):
            raise ValueError("Unknown Skill cancellation reason")
        # Cancellation metadata is diagnostic JSON, never executable policy.
        metadata = json.loads(json.dumps(details or {}, allow_nan=False))
        if not isinstance(metadata, dict) or len(json.dumps(metadata).encode("utf-8")) > 8192:
            raise ValueError("Skill cancellation details must be a bounded JSON object")
        task, lease = self._task, self._lease
        if task is not None and not task.done():
            if lease is not None and not lease.cancellation.is_set():
                lease.cancellation_reason = reason
                lease.cancellation_details = metadata
                lease.cancellation.set()
            await asyncio.shield(task)


def skill_lanes(session: RuntimeSession, registry: SkillRegistry, *, guard=None, **lanes):
    """Let trusted code partition one foreground lease into disjoint command sets.

    A lane runs one Skill at a time, including its cleanup. Different lanes
    may read the same observations. A normal Scheduler remains exclusive.
    No implicit parallelism is available to a prompt or a SkillPlan.
    """
    return _partition(session, registry, guard, lanes)


def reserve_skill(scheduler: SkillScheduler, skill_id: str):
    """Loan one disjoint actuator while preserving a caller's foreground scheduler."""
    registry = scheduler.registry
    groups = {"main": tuple(k for k in registry.definitions if k != skill_id), "reaction": (skill_id,)}
    return _partition(scheduler.session, registry, scheduler.execution_guard, groups, primary=scheduler)


@asynccontextmanager
async def _partition(session, registry, guard, lanes, *, primary=None):
    if not 2 <= len(lanes) <= 8 or guard is not None and (
            not callable(guard) or inspect.iscoroutinefunction(guard)):
        raise ValueError("Use 2–8 named lanes and an optional synchronous execution guard")
    token = object()
    definitions = {}
    assigned, owned = set(), set()
    for name, names in lanes.items():
        if (not name.isidentifier() or type(names) is not tuple or not 1 <= len(names) <= 128
                or any(type(n) is not str for n in names)
                or len(names) != len(set(names)) or assigned.intersection(names)):
            raise ValueError("Provide distinct, nonempty tuples of installed Skill identifiers")
        definitions[name] = {n: registry.definition(n) for n in names}
        claims = {c for d in definitions[name].values() for c in d.owned_command_capabilities}
        if claims & owned:
            raise ValueError("Two lanes cannot own the same command capability")
        owned.update(claims)
        assigned.update(names)
    if session in _FOREGROUND or primary is not None and primary._partition is not None:
        raise SkillError("command_ownership_conflict", "A foreground skill already owns this session")
    schedulers = {}
    for name, group in definitions.items():
        scheduler = primary if primary is not None and name == "main" else SkillScheduler(session, registry)
        scheduler._partition = token
        scheduler._lane = group
        scheduler.execution_guard = guard
        schedulers[name] = scheduler
    _FOREGROUND[session] = token
    try:
        yield dict(schedulers)
    finally:
        # Stop further admissions before cleanup can yield to a new caller.
        for scheduler in schedulers.values():
            scheduler._lane.clear()
        drain = asyncio.gather(*(s.cancel() for s in schedulers.values()), return_exceptions=True)
        def release(_):
            if _FOREGROUND.get(session) is token:
                _FOREGROUND.pop(session)
                if primary is not None:
                    primary._partition = None
        drain.add_done_callback(release)
        await asyncio.shield(drain)
