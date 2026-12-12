"""Small, typed, on-demand rule cards and interruptible, purposeful waiting."""
from __future__ import annotations

from typing import Literal, Self

from actor_runtime.skills import ActorSkill, SkillDefinition, SkillError, SkillModel, SkillTimeout
from pydantic import Field, JsonValue, model_validator

from . import WATCH, pb
from .handbook import handbook
from .play import READ, View, boundary

EFFECTS = {
    "Oil": "Light an unlit nearby torch. A field Light step instead uses job.",
    "Bread": "Speed x1.18 for 22 s. Cannot repeat while fed.",
    "Bandage": "Rescue self from bleeding or target a wounded person before dawn.",
    "Flour": "At an oven or leave a patch for 28 s. Tracks last 6.4 s.",
    "WispSalt": "Mark a target for 27 s. Tracks last 9.5 s.",
    "Crossbow": "Reusable game item. Requires Bolt. Stopping a changed monster twice wins.",
    "Bolt": "Consumed automatically by a Crossbow use. Read the item cooldown.",
    "Snare": "A temporary restraint on the path. Stopping an already held monster adds no credit.",
    "SunPowder": "Temporary dazzle and slow. Check the target's current state.",
    "MirrorCharm": "Only a personal sight_marked or sight_clear receipt identifies the target. "
                   "sight_veiled has no identity. Someone else's report is a claim.",
    "AshSeal": "Irreversible in-game removal. A civilian loss can lose the watch.",
    **{item: "Material for an engineer recipe. No direct use."
       for item in ("Resin", "Cloth", "Copper", "Glass", "SilverDust")},
}


class Question(SkillModel):
    topic: Literal["order", "profession", "item", "market", "council", "night", "watch", "speech"]
    item: str | None = Field(None, min_length=1, max_length=32)

    @model_validator(mode="after")
    def target(self) -> Self:
        if (self.topic == "item") != (self.item is not None) or self.item and self.item not in EFFECTS:
            raise ValueError("Supply one known item ID for an item question")
        return self


class Answer(SkillModel):
    topic: str
    card: dict[str, JsonValue]


def rule_card(q: Question, v: View):
    book = handbook()
    if q.topic == "order":
        order = v.work.order
        if not order.HasField("destination"):
            raise SkillError("no_order", "No order visible right now")
        return book.card(v.watch.trade, order.offer, order.stage)
    if q.topic == "profession":
        return book.trades[v.watch.trade].model_dump(exclude={"orders"})
    if q.topic == "item":
        row = next(i for i in book.items if i.id == q.item)
        return {**row.model_dump(), "effect": EFFECTS[q.item], "owned": v.total(q.item),
                "offers": [{"operation": op, "index": i, **stock.model_dump(mode="json")}
                           for op, i, stock in book.source(q.item)]}
    if q.topic == "market":
        return {"location": "Day. Use vigil.market with item, operation and max_spend. Ask item for materials.",
                "coins": v.watch.coins, "reach": book.shopReach,
                "buy": {s.item: s.coins for s in book.shop}, "make": {s.item: s.coins for s in book.recipes}}
    if q.topic == "speech":
        return {"rules": "During a watch use interact say with voice and text up to 80. Walls block, "
                "obstacles reduce range. Only talk and call turn corners. Whisper is audible to all nearby. "
                "An aside requires a single nearby target. Other addressed modes can be overheard. "
                "When wounded you can call. Changed forms cannot speak. Use speak in discussion only. "
                "No receipt reveals who listened. Only sight entries are direct observations.",
                "channels": list(v.watch.earshot.channels), "available": list(v.watch.earshot.available),
                "pixels": {"talk": 144, "whisper": 48, "call": 256, "aside": 26},
                "seconds": {"talk": 2.5, "whisper": 2, "call": 5, "aside": 2.5, "same_words": 12}}
    if q.topic == "council":
        return {"window": [book.bellStart, book.bellEnd], "discussionSeconds": book.discussionSeconds,
                "votingSeconds": book.votingSeconds, "cooldown": book.bellCooldown,
                "rules": "Bell once per day. Public speech every 1.6 s. Only others' seats or 0. "
                         "The top total must beat white stones including missed votes. "
                         "Tied leaders above white are decided by lot. A civilian exile with <=3 "
                         "voters loses for the village. Reported ballots are unverified."}
    if q.topic == "night":
        return {"roosts": list(book.roosts), "flightSeconds": book.flightSeconds,
                "flightCooldown": book.flightCooldown,
                "rules": "Marked in human form collects 3 distinct runes. Transform after .755. "
                         "Werewolves see recent scent for 4.2 s. Vampires fly from one open roost to another. "
                         "No hand use while changed. Patrol can interrupt dusk. Night ends .25. "
                         "Visible targets can disappear. A changing form masks civilian identity."}
    return {"watch": "One hidden monster. Reach 2 shared works including a field order. "
                     "Only village workers contribute. Rescue civilians before dawn. Expel or stop "
                     "the changed monster twice. The room alone resolves victory.",
            "daySeconds": 180, "pockets": book.pockets, "ordersPerDay": book.dailyOrders,
            "trade": book.trades[v.watch.trade].id, "items": list(EFFECTS)}


class Consult(ActorSkill):
    async def execute(self, context, arguments):
        return Answer(topic=arguments.topic, card=rule_card(arguments, View.read(context)))


class MonitorInput(SkillModel):
    reason: Literal["safety", "cooldown", "council", "recovery", "nightfall", "supplies", "listening"]
    seconds: float = Field(ge=.2, le=40)


class Wake(SkillModel):
    reason: str
    signal: str
    seconds: float


def cues(v: View):
    """Only actionable transitions. Neither gait, network traffic nor clock drift wake a monitor."""
    return {
        "phase": boundary(v.watch), "owner": (v.watch.wounded, v.watch.bleeding, v.watch.out),
        "movement": v.watch.can_move, "available": tuple(v.watch.available),
        "bench": v.work.workshop_cooldown > 0, "bell": v.watch.bell_open,
        "patients": frozenset(p.ref for p in v.nearby.people if p.wounded),
        "danger": frozenset(p.ref for p in v.nearby.people if p.ref == 10000),
        "speech": tuple((s.number, s.words) for s in v.council.seats if s.words),
        "heard": v.watch.earshot.recent[-1].number if v.watch.earshot.recent else 0,
    }


class Monitor(ActorSkill):
    async def execute(self, context, arguments):
        start = context.now()
        before = View.read(context)
        initial = cues(before)
        signal = "deadline"
        while (remaining := arguments.seconds - (context.now() - start)) > 0:
            try:
                await context.wait_observation(WATCH, pb.WatchObservation, after_sequence=before.sequence,
                                               timeout_seconds=min(1.25, remaining))
            except SkillTimeout:
                if remaining <= 1.25:
                    break
                raise
            before = View.read(context)
            current = cues(before)
            if key := next((k for k in initial if initial[k] != current[k]), None):
                signal = key
                break
        return Wake(reason=arguments.reason, signal=signal, seconds=context.now() - start)


def guidance_skills():
    def coherent(ctx):
        return View.read(ctx).phase != "ended"

    return (
        SkillDefinition("vigil.consult", "1.0.0", "Read a small public rule card. Use exact item ID "
                        "only for topic item. Includes current personal order or inventory if applicable.",
                        Question, Answer, Consult, READ, timeout_seconds=2, result_policy="session_only",
                        availability=coherent),
        SkillDefinition("vigil.monitor", "1.0.0", "Wait with an explicit reason and deadline. Wake earlier "
                        "on a change of injury, danger, speech, availability, cooldown or phase.",
                        MonitorInput, Wake, Monitor, READ, timeout_seconds=42, result_policy="session_only",
                        availability=coherent),
    )
