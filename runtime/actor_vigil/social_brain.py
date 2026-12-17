"""An installed, offline Vigil Brain. No session, transport or evaluator access."""
from __future__ import annotations

from collections import Counter
import time

from google.protobuf.json_format import ParseDict, ParseError
from pydantic import ValidationError

from actor_runtime.brains import SkillCall, SkillPlan
from actor_runtime.errors import ActorError
from actor_runtime.extensions import type_url
from actor_runtime.knowledge import KnowledgeRecord

from . import COUNCIL, NEARBY, WATCH, WORK, jobs, neighbours
from .events import FIELD, SIGHTS
from .play import OBSERVATIONS, View
from .social import Company, Perspective


def owner_view(ctx):
    """Decode just the phase-specific, mutually coherent public contract."""
    if ctx.game.game_id != "vigil":
        return
    snapshots = {}
    for row in ctx.observations:
        if row.capability_id in snapshots:
            return
        snapshots[row.capability_id] = row
    w = snapshots.get(WATCH)
    if w is None or not isinstance(w.value, dict):
        return
    stamp = w.value.get("stamp")
    if not isinstance(stamp, dict) or stamp.get("phase") not in FIELD | {"discussion", "voting"}:
        return
    required = {WATCH, WORK, NEARBY} if stamp["phase"] in FIELD else {WATCH, COUNCIL}
    values = []
    for cap, cls in OBSERVATIONS:
        if cap not in required:
            values.append(cls(stamp=values[0].stamp))
            continue
        row = snapshots.get(cap)
        if (not row or row.entity_id != ctx.actor_id or row.type_url != type_url(cls)
                or (row.truncated and not (cap == WATCH and row.history_omitted))
                or row.stale or row.expired or row.opaque or row.age_seconds >= 1.
                or row.sequence != w.sequence or row.revision != w.revision or not isinstance(row.value, dict)):
            return
        try:
            decoded = ParseDict(row.value, cls(), max_recursion_depth=12)
        except (ParseError, TypeError, ValueError):
            return
        if row.truncated and (not decoded.earshot.recent
                              or decoded.earshot.recent[0].number <= row.history_omitted):
            return
        if values and decoded.stamp != values[0].stamp:
            return
        values.append(decoded)
    return View(w.sequence, *values)


def observations(ctx, view):
    """Recover only earlier, evicted sightings from typed match memory.

    WorkingKnowledge enforces session scope. An aggressive player claim
    and an agent-authored hypothesis are never admissible as a sighting.
    """
    w = view.watch
    if not w.HasField("earshot"):
        return
    boundary = w.earshot.recent[0].number if w.earshot.recent else None
    for raw in ctx.working_knowledge:
        try:
            row = KnowledgeRecord.model_validate(raw)
        except ValidationError:
            continue
        if (row.kind != "historical_observation" or row.capability_id != WATCH
                or row.source_actor_id != ctx.actor_id or not 0 < row.sequence <= view.sequence
                or row.revision > w.stamp.revision or row.expires_at_unix_ms <= time.time() * 1000):
            continue
        info = row.content
        n, day, ref, kind = (info.get(k) for k in ("number", "day", "person", "kind"))
        if (type(n) is int and n > 0 and (boundary is None or n < boundary)
                and type(day) is int and 0 < day <= w.stamp.day and type(ref) is int
                and info.get("round") == w.stamp.round and info.get("observer") == w.earshot.self
                and info.get("historical") is True and isinstance(kind, str) and kind in SIGHTS
                and row.id == f"sighting-{n}" and row.source_event_id == f"{row.sequence}:{row.id}"):
            yield ref, kind


def idle(skills, reason, seconds, *, parallel_voice=False):
    if "vigil.monitor" not in skills:
        return SkillCall(skill_id="actor.wait", arguments={"duration_seconds": min(1., seconds)})
    if reason not in ("council", "nightfall", "recovery", "cooldown", "supplies"):
        reason = "listening" if reason in ("listen", "conversation", "exchange") else "safety"
    arguments = {"reason": reason, "seconds": seconds}
    if parallel_voice and reason == "council":
        arguments["parallel_voice"] = True
    return SkillCall(skill_id="vigil.monitor", arguments=arguments)


class SocialBrain:
    """Priority actions, dialogue and bounded plans on the standard ObjectiveRunner."""

    name = "vigil-social"
    seat = None
    scope = ""
    ballot = None
    planner = None

    def new_perspective(self, sightings=()):
        return Perspective(sightings=sightings)

    async def start(self, objective, catalog):
        self.agenda = Company(convene=True)
        self.perspective, self.pending = self.seat, None
        self.closed = False
        self.pending_treatment = None
        self.counts = Counter()
        self.cooldown = {}
        self.blocked = set()
        self.failures = Counter()

    def activity(self, goal=""):
        # Only an allowlisted public activity can enter an optional
        # answer. Never put an arbitrary goal or the provider's text in chat.
        seat = getattr(self, "perspective", None)
        if seat and seat.book:
            seat.book.activity = neighbours.ACTIVITY.get(goal, "")

    def feedback(self, ctx, now, view=None):
        self.activity()
        treatment, self.pending_treatment = self.pending_treatment, None
        result = ctx.previous_skill_result or {}
        if treatment and view and result.get("status") == "succeeded":
            day, phase, ref, stock = treatment
            patient = view.person(ref)
            if patient and not patient.wounded and view.total("Bandage") == stock - 1:
                self.perspective.book.treatments.add((day, phase, ref))
        pending, self.pending = self.pending, None
        if pending is None:
            return
        key, delay = pending
        if ctx.validation_error or result.get("status") != "succeeded":
            self.failures[key] += 1
            # If a partial plan or an interrupted action could have
            # changed the world, avoid blind repeats in this episode.
            if ctx.validation_error or self.failures[key] >= 2 or result.get("commands_sent") != 0:
                self.blocked.add(key)
            self.cooldown[key] = now + 1.
        else:
            self.cooldown[key] = now + delay

    async def decide(self, context):
        self.counts["decisions"] += 1
        skills = {s["id"] for s in context.available_skills}
        v = owner_view(context)
        if v is None:
            self.counts["incomplete"] += 1
            return idle(skills, "recovery", .5)
        now = time.monotonic()
        if self.perspective is None:
            self.perspective = self.new_perspective(observations(context, v))
        perspective = self.perspective
        sequence = jobs.from_view(v, context.actor_id, self.scope or f"round-{v.watch.stamp.round}")
        if (perspective.origin is not None and (sequence.boundary[:2] != perspective.origin
                or sequence.sequence < perspective.last
                or perspective.view.watch.stamp.round != v.watch.stamp.round)):
            self.counts["rejected"] += 1
            return idle(skills, "recovery", 1.)
        uses_planner = self.planner is not None and v.phase in FIELD
        if uses_planner and self.pending is not None:
            result = context.previous_skill_result or {}
            self.planner.completed(self.pending[0][0], result,
                                   result.get("status") == "succeeded" and not context.validation_error)
        self.feedback(context, now, v)
        frame = perspective.observe(sequence, v)
        agenda = self.agenda(frame)
        # All current Company recipes contain 1..3 unconditional calls.
        # Future conditional recipes stay on the Director until adapted.
        candidates = [g for g in agenda.goals if g.key not in self.blocked
                      and self.cooldown.get(g.key, 0.) <= now and g.feasible(frame)
                      and len(g.recipe.steps) <= 4 and all(hasattr(step, "action") and not step.when
                          and not step.fallback and step.action.name in skills for step in g.recipe.steps)]
        goal = max(candidates, key=lambda g: (g.priority, g.utility), default=None)
        if (self.seat is None and perspective.initiative and "vigil.say" in skills
                and (not goal or goal.priority < 70)):
            args = perspective.initiative.voice(frame, v, now)
            if args:
                self.counts["speech"] += 1
                return SkillCall(skill_id="vigil.say", arguments=args)
        chat = perspective.initiative.chat if perspective.initiative else None
        if "vigil.interact" in skills and chat and chat.ready_to_vote(v, now):
            self.counts["ready_to_vote"] += 1
            return SkillCall(skill_id="vigil.interact", arguments={"operation": "ready_to_vote"})
        if not goal:
            self.counts["monitor"] += 1
            if agenda.wait_reason == "conversation":
                self.counts["conversation_waits"] += 1
            # Only an installed reaction binds this private seat. It can reply
            # to every new line without restarting the foreground objective.
            return idle(skills, agenda.wait_reason, agenda.reconsider,
                        parallel_voice=self.seat is not None and v.phase == "discussion")
        if uses_planner:
            goal = self.planner.choose(v, candidates, goal, context)
            if goal is None:
                return idle(skills, "safety", .5)
            if isinstance(goal, SkillCall):
                return goal
        if goal.name == "vote" and self.ballot is not None:
            decision = await self.ballot.choose(self.scope, v, context.working_knowledge)
            if decision is None:
                return idle(skills, "council", .25)
            self.pending = goal.key, goal.cooldown
            self.counts[f"ballot_{decision.source}"] += 1
            return SkillCall(skill_id="vigil.interact", arguments={"operation": "vote", "index": decision.index})
        opening = getattr(perspective, "first_job", None)
        if not uses_planner and opening is not None and not opening.decided:
            # Share the watch's one opportunity across ObjectiveRunner restarts.
            # Apply it after speech, filtering and priority selection, as in Director.
            tier = sorted((g for g in candidates if g.priority == goal.priority), key=lambda g: -g.utility)
            names = tuple(g.name for g in tier)
            chosen = opening.select(frame, names)
            if chosen:
                goal = tier[names.index(chosen)]
                self.counts["first_" + chosen] += 1
        self.pending = goal.key, goal.cooldown
        self.activity(goal.name)
        if goal.name == "rescue" and perspective.book:
            patient = v.patient()
            if patient:
                self.pending_treatment = v.watch.stamp.day, v.phase, patient.ref, v.total("Bandage")
        if goal.name == "visit":
            self.counts["visit_plans"] += 1
        steps = []
        for step in goal.recipe.steps:
            action = step.action
            arguments = action.arguments
            # ObjectiveRunner delegates observation during a walk to the skill.
            # Director checks the incident prerequisite on its own wakeups.
            if goal.watch_prerequisite and goal.name == "approach" and action.name == "vigil.navigate":
                arguments = dict(arguments, follow_wound=True)
            steps.append(SkillCall(skill_id=action.name, arguments=arguments))
        self.counts["work"] += 1
        return steps[0] if len(steps) == 1 else SkillPlan(steps=steps)

    async def interrupt(self):
        self.activity()
        self.pending = None

    async def interrupt_decision(self):
        self.activity()
        self.pending = None

    async def close(self):
        self.activity()
        self.closed = True
        self.seat = self.perspective = self.pending = None
        self.ballot = None
        self.scope = ""

    def report(self):
        return {"provider": self.name, "closed": self.closed, **self.counts}


class CompanyBrain(SocialBrain):
    """Opt into a concurrent voice in a match. Standalone objectives stay serial."""

    name = "vigil-company"
    advisor = None

    def __init__(self, profile=None, *, planner=None):
        self.profile = profile
        self.planner = planner
        self.strategy_id = profile.sha256 if profile else None
        self._sources = {}

    def new_perspective(self, sightings=()):
        if not self.profile:
            return super().new_perspective(sightings)
        view = self.profile.open(sightings)
        self._sources = view.strategy_sources
        return view

    def bind(self, seat, scope):
        self.seat, self.scope = seat, scope
        self._sources = getattr(seat, "strategy_sources", {})

    def report(self):
        data = super().report()
        if self.profile:
            data.update(strategy_sha256=self.strategy_id, watch_sources=dict(self._sources))
        return data

    async def close(self):
        self._sources = dict(self._sources)
        await super().close()


class LocalBrain(CompanyBrain):
    """The match policy keeps a single scorer as episodes rotate."""
    name = "vigil-local"

    def __init__(self, folder, *, shared=None):
        super().__init__()
        self.folder = folder
        self._shared = shared
        # This identity is only compared within a policy. A filesystem
        # path must never enter any report, observation or decision cue.
        self.strategy_id = (self.name, folder, shared)

    def new_perspective(self, sightings=()):
        from .local_advisor import LocalAdvisor
        self.advisor = self._shared.advisor() if self._shared is not None else LocalAdvisor(self.folder)
        return Perspective(sightings=sightings, select=self.advisor)

    async def start(self, objective, catalog):
        if self.seat is None:
            raise ActorError("vigil_match_required", "Use vigil-local with the Vigil match policy")
        await super().start(objective, catalog)


def local(*, model=None, shared=None, **_):
    from .local_advisor import SharedScorer, folder
    if shared is not None:
        if model is not None or type(shared) is not SharedScorer:
            raise ActorError("vigil_model_invalid", "Choose one local scoring service or one model")
        return LocalBrain(shared.path, shared=shared)
    return LocalBrain(folder(model))


def provider(**_):
    return SocialBrain()


def company(*, model=None, planner=None, **_):
    if model is None:
        return CompanyBrain(planner=planner)
    from .strategy import Profile, load
    try:
        return CompanyBrain(model if type(model) is Profile else load(model), planner=planner)
    except ValueError:
        raise ActorError("vigil_strategy_invalid", "Select a valid local Vigil strategy with --model") from None
