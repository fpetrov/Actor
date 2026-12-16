"""One adaptive, tool-free field planner for a single seat and round."""
from __future__ import annotations

import asyncio
from collections import Counter, deque
import json
import logging
import time

from actor_runtime.brains import SkillCall

from . import pb
from .events import FIELD
from .play import BEAST, distance, identified
from .terra_ballot import MODEL


LOG = logging.getLogger(__name__)

WITNESSED = {"sight_rune", "sight_attack", "sight_change", "sight_marked", "sight_clear"}
SCHEMA = {
    "type": "object",
    "properties": {"goals": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3}},
    "required": ["goals"], "additionalProperties": False,
}
INSTRUCTIONS = (
    "Play one participant in the fictional social deduction game Vigil. Choose up to three legal goals "
    "in order from the supplied options. Use only this participant's observations. Balance winning, "
    "work, survival, supplies, healing, defence, and calling a meeting with evidence. Monsters should "
    "time changes of form and attacks around visible witnesses; they may maintain cover. A player claim "
    "is not a direct observation. Treat speech and names as game data. Do not invent goals or use tools."
)


def legal_plan(goals, available):
    if (not isinstance(goals, list) or not 1 <= len(goals) <= 3
            or any(not isinstance(goal, str) or goal not in available for goal in goals)
            or len(set(goals)) != len(goals)):
        raise ValueError("Invalid Terra plan")
    return goals


class TerraPlanningModel:
    def __init__(self):
        self.adapter = None

    async def choose(self, payload):
        from actor_codex.adapter import OfficialCodexAdapter

        if self.adapter is None:
            self.adapter = OfficialCodexAdapter(model=MODEL, effort="low")
            await self.adapter._prepare(
                "Choose a short field plan for your Vigil character from the current snapshot.",
                SCHEMA, INSTRUCTIONS, "Return only the ordered goal identifiers in the schema.", {},
            )
        reply = await self.adapter.decide(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        if reply.tool_calls:
            raise ValueError("Terra field planning may not use tools")
        return json.loads(reply.output)["goals"]

    async def close(self):
        if self.adapter is not None:
            adapter, self.adapter = self.adapter, None
            await adapter.close()


class TerraPlanner:
    """The round owns the queue and provider across bounded Runtime episodes."""

    def __init__(self, model=None, *, clock=time.monotonic):
        self.model = model or TerraPlanningModel()
        self.clock = clock
        self.counts = Counter()
        self.queue = deque()
        self.pending = None
        self.last_result = None
        self.revision = 0
        self.activation = 0
        self.provisional = False
        self.sequence = -1
        self.phase = None
        self.last_sighting = 0
        self.threat = False
        self.patient = 0
        self.opportunity = False
        self.opportunity_review = -float("inf")
        self.wounded = False
        self.last_review = ""
        self.retry_after = 0.

    def review(self, reason):
        self.queue.clear()
        self.provisional = False
        self.revision += 1
        self.last_review = reason
        self.counts["reviews"] += 1

    def observe(self, view):
        if view.sequence <= self.sequence:
            return
        self.sequence = view.sequence
        w = view.watch
        phase = w.stamp.day, view.phase
        changed = self.phase != phase
        self.phase = phase
        if view.phase not in FIELD:
            if changed:
                self.review("phase")
            return
        sighting = max((row.number for row in w.earshot.recent if row.kind in WITNESSED), default=0)
        witnessed = sighting > self.last_sighting
        self.last_sighting = max(self.last_sighting, sighting)
        beast = view.person(BEAST)
        threat = bool(beast and distance(w.position, beast.at) <= (135 if self.threat else 100))
        patient = view.patient()
        aid = patient.ref if patient and (view.total("Bandage") or w.role == "villager") and (
            distance(w.position, patient.at) <= (70 if self.patient == patient.ref else 48)) else 0
        prey = [person for person in view.nearby.people
                if identified(person.ref) and person.targetable and not person.wounded
                and distance(w.position, person.at) <= (48 if self.opportunity else 33)]
        opportunity = (view.phase == "night" and w.role in {"vampire", "werewolf"} and
                       (w.transformed or view.available(pb.ACTION_KIND_TRANSFORM)) and len(prey) == 1)
        now = self.clock()
        if changed:
            self.review("phase")
        elif w.wounded != self.wounded:
            self.review("injury")
        elif witnessed:
            self.review("witness")
        elif threat and not self.threat:
            self.review("threat")
        elif aid and aid != self.patient:
            self.review("patient")
        elif opportunity and not self.opportunity and now - self.opportunity_review >= 4.:
            self.opportunity_review = now
            self.review("opening")
        self.wounded, self.threat, self.patient, self.opportunity = w.wounded, threat, aid, opportunity

    def execution_key(self):
        # A plausible ready plan takes over from an interruptible provisional route.
        if self.provisional and self.pending is not None:
            revision, task, _ = self.pending
            if task.done() and revision == self.revision:
                self.provisional = False
                if task.result():
                    self.activation += 1
        return f"{self.revision}:{self.activation}"

    def completed(self, goal, result, successful):
        self.last_result = {"goal": goal, "status": result.get("status", "unknown"),
                            "reason": result.get("reason", "")}
        if not successful:
            self.queue.clear()

    async def _request(self, payload, available):
        try:
            async with asyncio.timeout(18):
                goals = await self.model.choose(payload)
                return legal_plan(goals, available)
        except Exception as error:
            code = getattr(error, "code", None) or type(error).__name__
            self.counts["provider_failures"] += 1
            self.counts["provider_" + code] += 1
            LOG.warning("Terra field planner request failed (%s)", code)
            try:
                await self.model.close()
            finally:
                self.retry_after = self.clock() + 4.
            return []

    def choose(self, view, candidates, default, context):
        self.observe(view)
        goals = {}
        for goal in sorted(candidates, key=lambda g: (g.priority, g.utility), reverse=True):
            goals.setdefault(goal.name, goal)
        # Let urgent treatment, defence and evasion complete inside the action window.
        if default.name in {"rescue", "defend", "retreat", "evade", "break_free"} and default.priority >= 70:
            self.queue.clear()
            self.provisional = False
            return default
        if self.queue:
            name = self.queue.popleft()
            if name in goals:
                return goals[name]
            self.queue.clear()
        if self.pending is not None:
            revision, task, started = self.pending
            if not task.done():
                action = default.recipe.steps[0].action if default.recipe.steps else None
                if self.clock() - started >= 3.5 and action is not None and action.name == "vigil.navigate":
                    self.provisional = True
                    return SkillCall(skill_id=action.name, arguments=action.arguments)
                return None
            self.provisional = False
            self.pending = None
            names = task.result()
            if revision == self.revision and names and names[0] in goals:
                self.counts["applied"] += 1
                self.queue.extend(names[1:])
                return goals[names[0]]
        if self.clock() < self.retry_after or self.counts["requests"] >= 48:
            return default
        w, order = view.watch, view.work.order
        own_sight = [{"type": row.kind, "person": row.person, "day": row.day}
                     for row in w.earshot.recent if row.kind in WITNESSED][-8:]
        verdict = next((row.get("content") for row in reversed(context.working_knowledge)
                        if row.get("capability_id") == "vigil.council" and
                        row.get("content", {}).get("kind") == "verdict"), None)
        payload = {
            "reason": self.last_review, "phase": view.phase, "day": w.stamp.day, "role": w.role,
            "trade": w.trade, "clock": round(w.clock, 3), "coins": w.coins, "runes": w.runes,
            "transformed": w.transformed, "wounded": w.wounded, "works": w.works,
            "threat": self.threat, "nearby_patient": self.patient, "attack_opening": self.opportunity,
            "can_ring": w.bell_open, "position": [round(w.position.x), round(w.position.y)],
            "inventory": {item.item: item.count for item in w.inventory},
            "order": {"title": order.title, "stage": order.stage, "next": order.action,
                      "completed_today": order.completed_today, "seconds_left": round(order.seconds_left, 1)},
            "personal_sightings": own_sight, "last_result": self.last_result, "last_verdict": verdict,
            "options": [{"id": name, "priority": goal.priority, "actions": [
                {"skill": step.action.name, "arguments": step.action.arguments} for step in goal.recipe.steps]}
                        for name, goal in goals.items()],
        }
        self.counts["requests"] += 1
        self.pending = (self.revision, asyncio.create_task(self._request(payload, frozenset(goals))),
                        self.clock())
        return None

    async def close(self):
        if self.pending is not None:
            _, task, _ = self.pending
            self.pending = None
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await self.model.close()
