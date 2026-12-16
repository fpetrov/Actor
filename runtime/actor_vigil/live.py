"""Select optional short-lived speech acts without interrupting field work."""
from __future__ import annotations

from .handbook import handbook

from actor_autonomy.inference import Cue, Opportunity
from .counsel import SITUATIONS, key


class LiveSpeaker:
    """One actor's advisor. It never owns a command, speaks, or chooses a name."""

    def __init__(self, select, *, budget=6, timeout=.9):
        self.gate = Opportunity(select, budget=budget, seconds=timeout)

    @staticmethod
    def cue(frame, choice):
        x = frame.facts
        name = key(x["role"] != "villager", choice)
        scene = SITUATIONS.get(name)
        if (not scene or set(choice.labels) != set(scene.actions) or x["danger"] or x["wounded"]
                or x["patient"] or x["heard_request"] or x["heard_danger"] or x["changing"]):
            # Emergencies should go straight to the ordinary local policy.
            return None
        # Only coarse, finite game features. No private words or player
        # identities. The exact candidate and receipt stay in the guard.
        return Cue(name, scene.actions, {
            "field": x["phase"] in ("day", "night"), "marked": x["role"] != "villager",
            "work": x["works"] >= handbook().watchWorkGoal and not x["need_field"], "aid": bool(x["item.bandage"]),
            "partners": bool(x["allies"]), "sight": x["private_sighting"],
            "suspicion": bool(x["suspected"]), "conflict": bool(x["distrust"]),
        })

    def __call__(self, frame, choice):
        cue = self.cue(frame, choice)
        if cue is None:
            self.gate.discard()
            return None
        x = frame.facts
        token = f'{x["day"]}.{choice.topic}.{choice.trigger}'
        return self.gate.poll(frame, token, cue, guard=(choice, x["receipt"]))

    async def close(self):
        await self.gate.close()

    def discard(self):
        self.gate.discard()
