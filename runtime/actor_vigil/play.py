"""Read one guest's view and run renewable movement inside a revocable Skill lease."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal, Self

from actor.core.v1 import actor_pb2 as core
from actor_runtime.skills import CapabilityRequirement, SkillContext, SkillError, SkillModel, SkillTimeout
from pydantic import Field, model_validator

from . import ACT, COUNCIL, NAVIGATE, NEARBY, VOICE, WATCH, WORK, pb
from .handbook import handbook

OBSERVATIONS = ((WATCH, pb.WatchObservation), (WORK, pb.WorkObservation),
                (NEARBY, pb.NearbyObservation), (COUNCIL, pb.CouncilObservation))
READ = tuple(CapabilityRequirement(cap, cls, "observation", 1.0) for cap, cls in OBSERVATIONS)
MOVE = CapabilityRequirement(NAVIGATE, pb.NavigateCommand, "command")
ACTION = CapabilityRequirement(ACT, pb.ActionCommand, "command")
SPEECH = CapabilityRequirement(VOICE, pb.VoiceCommand, "command")
BEAST = 10000  # Anonymous visual handle. Never a participant in a private earshot.


def identified(ref: int) -> bool:
    """Only ordinary resident handles can be tracked across observations."""
    return ref > 0 and ref != BEAST


def distance(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def boundary(watch) -> tuple[int, int, str]:
    stamp = watch.stamp
    return stamp.round, stamp.day, stamp.phase


@dataclass(frozen=True)
class View:
    sequence: int
    watch: pb.WatchObservation
    work: pb.WorkObservation
    nearby: pb.NearbyObservation
    council: pb.CouncilObservation

    @classmethod
    def read(cls, context: SkillContext) -> Self:
        # No await between reads. Never combine an old puzzle/ballot with a
        # new owner stamp, even if one part of a malformed frame was dropped.
        entries = [context.observation_entry(cap, msg) for cap, msg in OBSERVATIONS]
        return cls.assemble(entries)

    @classmethod
    def assemble(cls, entries) -> Self:
        if any(entry is None for entry in entries):
            raise SkillError("missing_view", "Wait for all four owner observations")
        if any(entry.sequence != entries[0].sequence or entry.payload.stamp != entries[0].payload.stamp
               for entry in entries[1:]):
            raise SkillError("incoherent_view", "Wait for a complete owner snapshot")
        return cls(entries[0].sequence, *(e.payload for e in entries))

    @property
    def phase(self):
        return self.watch.stamp.phase

    @property
    def discussion_seconds(self):
        """Prefer the current authority clock over the installed defaults."""
        if self.phase == "discussion":
            duration = self.watch.phase_duration_seconds
            if 0 < duration <= 120:
                return duration
            # Captured watches before extension 1.5 have no duration field.
            if self.watch.phase_seconds_left <= 23:
                return 23.
        return handbook().discussionSeconds

    @property
    def at_council(self):
        return (self.phase in ("ringing", "discussion", "voting", "verdict")
                and not self.watch.out and self.council.self > 0)

    @property
    def called_by_self(self):
        """Owner's council receipt. Other callers and patrols cannot produce it."""
        return self.at_council and self.council.called_by_self

    def available(self, kind):
        return kind in self.watch.available

    def total(self, item: str) -> int:
        return sum(p.count for p in self.watch.inventory if p.item == item)

    def pocket(self, slot: int):
        return next((p for p in self.watch.inventory if p.slot == slot), None)

    def person(self, target: int):
        return next((p for p in self.nearby.people if p.ref == target), None)

    def prey(self):
        return (p for p in self.nearby.people if identified(p.ref) and not p.wounded and not p.flying)

    def patient(self, ref=None):
        """Use the same ordered visible candidates in the planner and the skill."""
        return next((p for p in self.nearby.people if p.wounded and not p.flying and identified(p.ref)
                     and (ref is None or p.ref == ref)), None)

    def closest(self, sites):
        return min(sites, key=lambda p: distance(self.watch.position, p), default=None)


class Destination(SkillModel):
    place: Literal["order", "workshop", "belfry", "shop", "engineer", "bell_clue", "rune", "roost",
                   "patrol", "cache", "pickup", "snare", "fire", "torch", "paw", "footprint",
                   "person", "point"]
    x: float | None = Field(None, ge=0)
    y: float | None = Field(None, ge=0)
    target: int | None = Field(None, ge=1)
    roost: int | None = Field(None, ge=0, le=4)
    within: float = Field(14, ge=2, le=64)

    @model_validator(mode="after")
    def specific(self) -> Self:
        if any((self.place == "point") != (value is not None) for value in (self.x, self.y)):
            raise ValueError("Only point requires x and y")
        if (self.place == "person") != (self.target is not None):
            raise ValueError("Only person requires a visible target handle")
        if self.roost is not None and self.place != "roost":
            raise ValueError("Specify an index only for a roost")
        return self

    def resolve(self, view: View) -> pb.Point:
        point = None
        work = view.work
        if self.place == "point":
            point = pb.Point(x=self.x, y=self.y)
        elif self.place == "person":
            person = view.person(self.target)
            if person is not None:
                point = person.at
        elif self.place == "order":
            if work.order.HasField("destination"):
                point = work.order.destination
        elif self.place in ("shop", "engineer", "workshop", "belfry"):
            if work.HasField(self.place):
                point = getattr(work, self.place)
        elif self.place == "bell_clue":
            if work.bell_clue.HasField("at"):
                point = work.bell_clue.at
        else:
            point = view.closest(site.at for site in view.nearby.sites
                                 if site.kind == self.place and (self.roost is None or self.roost == site.index))
        if point is None:
            raise SkillError("destination_missing", "No visible destination for this request")
        return point


class Player:
    """One execution, one phase, one owner. No direct access to a room or authority."""

    def __init__(self, context: SkillContext):
        self.ctx = context
        self.start = View.read(context)
        self.steering = self.holding = self.opened = False

    def view(self, *, allow_phase=False) -> View:
        view = View.read(self.ctx)
        if (view.watch.stamp.round != self.start.watch.stamp.round
                or not allow_phase and boundary(view.watch) != boundary(self.start.watch)):
            raise SkillError("watch_changed", "The round, day or phase changed")
        return view

    async def until(self, predicate, seconds: float = 2, *, allow_phase=False,
                    reason="effect_unconfirmed") -> View:
        deadline = self.ctx.now() + seconds
        while True:
            view = self.view(allow_phase=allow_phase)
            if predicate(view):
                return view
            remaining = deadline - self.ctx.now()
            if remaining <= 0:
                raise SkillTimeout(reason, "The required change was not observed before the deadline")
            await self.ctx.wait_observation(WATCH, pb.WatchObservation, after_sequence=view.sequence,
                                            timeout_seconds=min(1.2, remaining))

    async def send(self, cap, request):
        number = self.ctx.command(cap, request, ttl_ms=750)
        ack = await self.ctx.wait_command(number, timeout_seconds=1.2)
        if ack.status != core.COMMAND_STATUS_ACCEPTED:
            if (ack.status == core.COMMAND_STATUS_REJECTED and ack.error.code == "WatchChanged"
                    and request.HasField("expected") and not self.holding and not self.opened):
                # The receipt can beat the new owner snapshot. Without a barrier, alternate
                # goals dispatch against the same rejected stamp. Stop now, never replay.
                # An open bench or held key needs immediate Skill cleanup instead.
                self.stop_route()
                try:
                    await self.until(lambda v: v.watch.stamp != request.expected, seconds=1., allow_phase=True)
                except SkillError as error:
                    if error.code not in {"watch_changed", "stale_world_state", "observation_timeout",
                                          "effect_unconfirmed"}:
                        raise
            raise SkillError("dispatch_rejected", "Dispatch expired or was rejected",
                             {"capability": cap, "status": ack.status, "code": ack.error.code[:64]})

    async def act(self, kind, **fields) -> View:
        before = self.view()
        if not before.available(kind):
            raise SkillError("action_unavailable", "This action is not currently offered")
        if kind == pb.ACTION_KIND_TOOL:
            self.holding = bool(fields.get("hold"))
        if kind == pb.ACTION_KIND_BEGIN:
            self.opened = True
        await self.send(ACT, pb.ActionCommand(expected=before.watch.stamp, kind=kind, **fields))
        return before

    async def walk(self, destination: Destination, *, seconds=50, early=None, guard=None,
                   confirm_stop=False) -> View:
        """Revalidate the destination, renew steering and require progress along a real route."""
        renew = 0
        best_direct = best_route = math.inf
        started = progress = self.ctx.now()
        retries = 0
        try:
            while True:
                view = self.view()
                if guard is not None and not guard(view):
                    raise SkillError("destination_changed", "The goal changed while walking")
                done = early is not None and early(view)
                if not done:
                    goal = destination.resolve(view)
                    d = distance(view.watch.position, goal)
                    done = d <= destination.within
                if done:
                    if confirm_stop and self.steering:
                        await self.send(NAVIGATE, pb.NavigateCommand(stop=True))
                        self.steering = False
                        return self.view()
                    return view
                if not view.watch.can_move:
                    raise SkillError("motion_blocked", "Movement unavailable")
                now = self.ctx.now()
                if now - started > seconds:
                    raise SkillTimeout("route_deadline", "Movement exceeded its travel budget")
                route = view.watch.route_remaining
                if d < best_direct - 3 or 0 < route < best_route - 3:
                    progress = now
                    best_direct = min(best_direct, d)
                    if route > 0:
                        best_route = min(best_route, route)
                if now - progress >= 2.5:
                    if retries:
                        raise SkillError("route_blocked", "No net route progress after replanning",
                            {"goal": [round(goal.x), round(goal.y)], "remaining": route,
                             "position": [round(view.watch.position.x), round(view.watch.position.y)],
                             "distance": round(d), "closest": round(best_direct)})
                    # Ask the real client to discard its path. Reset only the timer.
                    await self.send(NAVIGATE, pb.NavigateCommand(stop=True))
                    retries += 1
                    progress = self.ctx.now()
                    renew = 0
                    continue
                if now >= renew:
                    self.steering = True
                    await self.send(NAVIGATE, pb.NavigateCommand(expected=view.watch.stamp,
                                    destination=goal, within=destination.within))
                    renew = now + .25
                await self.ctx.wait_observation(WATCH, pb.WatchObservation, after_sequence=view.sequence,
                                                timeout_seconds=1.2)
        finally:
            if not self.ctx.cancelled:
                self.stop_route()

    def stop_route(self):
        if self.steering:
            self.ctx.command(NAVIGATE, pb.NavigateCommand(stop=True), ttl_ms=750)
            self.steering = False

    def cleanup(self):
        self.stop_route()
        if self.holding or self.opened:
            current = self.ctx.observation(WATCH, pb.WatchObservation)
            if boundary(current) == boundary(self.start.watch):
                if self.opened and pb.ACTION_KIND_CLOSE in current.available:
                    self.ctx.command(ACT, pb.ActionCommand(expected=current.stamp, kind=pb.ACTION_KIND_CLOSE))
                elif self.holding and pb.ACTION_KIND_TOOL in current.available:
                    self.ctx.command(ACT, pb.ActionCommand(expected=current.stamp, kind=pb.ACTION_KIND_TOOL,
                                                            tool="release"))
