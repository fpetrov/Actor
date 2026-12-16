"""A deterministic local baseline. Reads the same bounded snapshots as a remote Brain."""
from __future__ import annotations

from .handbook import handbook

import math

from actor_runtime.brains import SkillCall

from . import COUNCIL, NEARBY, WATCH, WORK


def snapshot(context, capability):
    return next((record.value for record in context.observations
                 if record.capability_id == capability and record.value and not record.stale), {})


def call(name, **args):
    return SkillCall(skill_id="vigil." + name, arguments=args)


def act(operation, **args):
    return call("interact", operation=operation, **args)


def nearest(watch, people):
    def distance(person):
        return math.hypot(*(watch.get("position", {}).get(k, 0) - person.get("at", {}).get(k, 0)
                            for k in ("x", "y")))
    return min(people, key=distance, default=None)


class VigilPilot:
    async def start(self, objective, catalog):
        self.turns = 0
        self.closed = self.spoken = False
        self.attempts = {}
        self.last_failure = ""

    def blocked(self, name):
        return self.attempts.get(name, 0) >= 2 or self.last_failure == name

    async def decide(self, context):
        self.turns += 1
        skills = {s["id"].removeprefix("vigil.") for s in context.available_skills}
        w, local = snapshot(context, WATCH), snapshot(context, NEARBY)
        work, council = snapshot(context, WORK), snapshot(context, COUNCIL)
        phase = w.get("stamp", {}).get("phase")
        available = {name.removeprefix("ACTION_KIND_").lower() for name in w.get("available", [])}
        result = context.previous_skill_result or {}
        self.last_failure = ""
        if result.get("status") in ("failed", "timed_out"):
            name = result["skill_id"].removeprefix("vigil.")
            self.attempts[name] = self.attempts.get(name, 0) + 1
            self.last_failure = name

        def wait(reason, seconds):
            if "monitor" in skills:
                return call("monitor", reason=reason, seconds=seconds)
            return SkillCall(skill_id="actor.wait", arguments={"duration_seconds": min(1, seconds)})

        def ready(name):
            return name in skills and not self.blocked(name)

        if not w or w.get("out") or w.get("changing"):
            return wait("recovery", 1)
        if phase in ("discussion", "voting"):
            if phase == "discussion" and not self.spoken and "speak" in available:
                self.spoken = True
                if w.get("works", 0) < handbook().watchWorkGoal:
                    return act("speak", text="Работа ещё есть. Кто возьмёт полевое поручение?")
                return act("speak", text="Дела сделаны. У кого есть повязка на ночь?")
            if phase == "voting" and "vote" in available and not council.get("voted"):
                # The baseline abstains in the absence of verified evidence.
                return act("vote", index=0)
            return wait("council", 12)
        if not w.get("canMove"):
            if "puzzle" in work and ready("craft"):
                return call("craft")
            return wait("recovery", 2)
        if self.last_failure == "interact":
            return wait("cooldown", 1)
        people = local.get("people", [])
        items = {p["item"] for p in w.get("inventory", [])}
        coins = w.get("coins", 0)
        if w.get("bleeding") and "rescue" in available:
            return act("rescue")
        if w.get("role") in ("vampire", "werewolf"):
            if w.get("transformed"):
                if "interact" in available:
                    return act("interact")
                if w.get("lungeCooldown", 0) > 0:
                    return wait("cooldown", max(.3, w["lungeCooldown"]))
                target = nearest(w, (p for p in people if not p.get("wounded") and not p.get("flying")))
                if ready("navigate") and target:
                    return call("navigate", place="person", target=target["ref"], within=10)
                if ready("navigate") and not people and "belfry" in work:
                    return call("navigate", place="belfry")
                return wait("safety", 3)
            if "transform" in available:
                return act("transform")
            if ready("runes") and w.get("runes", 0) < 3 and any(
                    site.get("kind") == "rune" for site in local.get("sites", [])):
                return call("runes")
            # A legal activity in human form can earn the same personal wage.
            if phase == "day" and w.get("clock", 0) < .61 and ready("craft") and coins < 5:
                return call("craft")
            return wait("nightfall", 15)
        if ready("rescue") and any(p.get("wounded") for p in people) and "Bandage" in items:
            return call("rescue")
        if phase == "day":
            if w.get("fieldOrderRequired") and ready("field_order"):
                return call("field_order")
            if w.get("works", 0) < handbook().watchWorkGoal:
                if ready("craft"):
                    return call("craft")
                if ready("field_order"):
                    return call("field_order")
            if coins >= 3 and "Bandage" not in items and ready("market"):
                return call("market", item="Bandage", max_spend=3)
            if "salvage" in available and not self.blocked("interact"):
                return act("salvage")
            if ready("craft") and "Bandage" not in items and coins < 3:
                return call("craft")
        if phase == "night" and "Bandage" in items and ready("navigate"):
            clue = work.get("bellClue", {})
            if clue.get("kind") == "wounded":
                return call("navigate", place="bell_clue")
        return wait("safety", 12)

    async def interrupt(self):
        pass

    async def interrupt_decision(self):
        pass

    async def close(self):
        self.closed = True

    def report(self):
        return {"provider": "vigil-pilot", "decisions": self.turns, "closed": self.closed}


def pilot(**_):
    return VigilPilot()
