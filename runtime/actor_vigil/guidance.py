"""Small, typed, on-demand rule cards and interruptible, purposeful waiting."""
from __future__ import annotations

from typing import Literal, Self, get_args

from actor_runtime.skills import ActorSkill, SkillDefinition, SkillError, SkillModel, SkillTimeout
from pydantic import Field, JsonValue, model_validator

from . import WATCH, pb
from .actions import Operation, counter_open, indexed_choices
from .dialogue import SAYINGS
from .handbook import handbook
from .play import BEAST, READ, Destination, View, boundary, identified
from . import retreat
from .supplies import Bag, diagnose

FORMAL_ACCUSATION = SAYINGS["accuse"][0].format(who="{name}")

EFFECTS = {
    "Oil": "Light an unlit nearby torch. A field Light step instead uses job.",
    "Bread": "Speed x1.18 for 22 s. Cannot repeat while fed.",
    "Bandage": "Rescue self from bleeding or target a wounded person before dawn.",
    "Flour": "At an oven or leave a patch for 28 s. Tracks last 6.4 s.",
    "WispSalt": "Mark a target for 27 s. Tracks last 9.5 s.",
    "Crossbow": "Reusable game item. Requires Bolt. A hit briefly restrains the target.",
    "Bolt": "Consumed automatically by a Crossbow use. Read the item cooldown.",
    "Snare": "A temporary restraint on the path. Stopping an already held monster adds no credit.",
    "SunPowder": "Temporary dazzle and slow. Check the target's current state.",
    "MirrorCharm": "Only a personal sight_marked or sight_clear receipt identifies the target. "
                   "sight_veiled has no identity. Someone else's report is a claim.",
    "AshSeal": "Irreversible in-game removal. A civilian loss can lose the watch.",
    **{item: "Material for an engineer recipe. No direct use."
       for item in ("Resin", "Cloth", "Copper", "Glass", "SilverDust")},
}


Topic = Literal["order", "profession", "item", "market", "council", "night", "watch", "speech",
                "controls", "contacts", "timeline", "cooperation", "patrol", "options", "offer", "outlook",
                "companion", "street"]


class Question(SkillModel):
    topic: Topic
    item: str | None = Field(None, min_length=1, max_length=32)

    @model_validator(mode="after")
    def target(self) -> Self:
        if (self.topic in ("item", "offer")) != (self.item is not None) or self.item and self.item not in EFFECTS:
            raise ValueError("Supply one known item ID for item or offer only")
        return self


class Answer(SkillModel):
    topic: str
    card: dict[str, JsonValue]


def speaking_modes(v: View) -> list[str]:
    """Combine room settings, the local voice list and the current action mask."""
    ear = v.watch.earshot
    if v.phase == "discussion" and v.available(pb.ACTION_KIND_SPEAK) and "council" in ear.channels:
        return ["council"]
    if v.phase in ("day", "night") and v.available(pb.ACTION_KIND_SAY):
        return [m for m in ear.available if m in ear.channels and m != "council"]
    return []


def rule_card(q: Question, v: View):
    book = handbook()
    clock, speech = book.clock, book.speech
    if q.topic == "outlook":
        from .expectation import outlook
        return outlook(v)
    if q.topic == "companion":
        from .companion import card
        return card(v)
    if q.topic == "street":
        from .street import card
        return card(v, speaking_modes(v))
    if q.topic == "offer":
        bag = Bag.read(v.watch)
        offers = {}
        for op, index, stock in book.source(q.item):
            gap = diagnose(bag, stock, v.watch.coins)
            offers[op] = {
                "index": index, "quantity": stock.quantity, "price": stock.coins,
                "shortCoins": gap.coins, "shortItems": dict(gap.ingredients), "fits": gap.fits,
                "canTradeHere": counter_open(v, op) and gap.feasible,
                "fitsAfterSelect": [{"slot": i, "item": bag.slots[i - 1][0]} for i in gap.select],
            }
        return {"revision": v.watch.stamp.revision, "item": q.item, "offers": offers,
                "canSelect": v.available(pb.ACTION_KIND_SELECT),
                "rules": "Shortfalls use your current purse and pockets at either counter. "
                         "Fits is unknown until materials are present. If needed, each listed select "
                         "would make space after crafting. Choose at most one, then check again. "
                         "Only canTradeHere includes location and phase. Apply your own spending limit."}
    if q.topic == "options":
        allowed = indexed_choices(v)
        return {"revision": v.watch.stamp.revision,
                "buy": {book.shop[i].item: i for i in allowed["buy"]},
                "make": {book.recipes[i].item: i for i in allowed["make"]},
                "vote": list(allowed["vote"]), "fly": list(allowed["fly"]),
                "rules": "Use vigil.interact with operation and index. Prices and quantities are on the item card. "
                         "Buy and make check your coins, recipe and pockets, before personal budget limits. "
                         "Vote uses seats or 0 to abstain. Fly lists other open roosts. Recheck after every action."}
    if q.topic == "controls":
        available = [op for op in get_args(Operation) if v.available(pb.ActionKind.Value(
            "ACTION_KIND_" + op.upper()))]
        return {"phase": v.phase, "canMove": v.watch.can_move, "operationsHere": available,
                "destinations": list(get_args(Destination.model_fields["place"].annotation)),
                "rules": "Use vigil.navigate with place. For person supply a visible target ref, "
                         "for point supply x and y. A changed vampire can use vigil.travel to include a flight. "
                         "For vigil.interact choose an available operation. "
                         "Each is conditional on its own arguments. Start belongs to the host. "
                         "Select the pocket by slot (1 to 5) and item. Select again to clear your hand. "
                         "Swap needs other_slot. Drop leaves one unit unless whole_stack is true. "
                         "Buy, make and fly take a zero-based index. Vote takes a seat or zero."}
    if q.topic == "timeline":
        w = v.watch
        card = {"phase": v.phase, "day": w.stamp.day, "clock": w.clock, "phaseSecondsLeft": w.phase_seconds_left,
                "phaseDurationSeconds": w.phase_duration_seconds,
                "daySeconds": clock.daySeconds, "bellWindow": [book.bellStart, book.bellEnd], "bellOpen": w.bell_open,
                "nightStarts": clock.night, "dawn": clock.dawn, "start": clock.start,
                "rules": "Estimates assume uninterrupted clock time. "
                f"Meetings stop the clock. After an ordinary verdict the watch may resume at {clock.afterCouncil:g}. "
                "Patrol and other travellers can cut travel short. Check the current phase before resuming."}
        if v.phase == "day":
            card.update(secondsUntilBellWindow=round(book.seconds_to(w.clock, book.bellStart), 2),
                        secondsUntilBellCloses=round(book.seconds_to(w.clock, book.bellEnd), 2))
        if v.phase == "night":
            card["secondsUntilDawn"] = round(clock.until_dawn(w.clock), 2)
        return card
    if q.topic == "contacts":
        # No player strings, unseen locations, identity guesses or global rosters.
        available = set(speaking_modes(v))
        people = []
        if available and "council" not in available:
            for p in v.nearby.people:
                modes = sorted(set(p.addressable) & available)
                if modes:
                    people.append({"target": p.ref, "voices": modes})
        return {"addressable": people[:8], "partial": v.nearby.partial or len(people) > 8,
                "cooldown": v.watch.earshot.cooldown,
                "canSpeakAtCouncil": "council" in available,
                "rules": "Local targets are visible refs. Only aside is private. Anyone who hears "
                         "a directed whisper, call or talk may act on it. Check again after moving. "
                         "Council is public. An empty list does not imply you are alone."}
    if q.topic == "cooperation":
        from .dialogue import LANDMARKS, SAYINGS
        phrases = {key: SAYINGS[key][0] for key in (
            "invite_kit", "accept_kit", "invite_watch", "accept_watch", "invite_bell", "accept_bell", "repeat",
            "respond", "relieved", "spare", "lay", "no_spare")}
        from .sharing import offer
        exchange = offer(v)
        phrases.update(alarm="Я ранен у мельницы!", request="Помогите, раненый у лавки!")
        return {"phrases": phrases,
            "exchange": exchange.model_dump() if exchange else None,
            "places": LANDMARKS,
            "rules": "Target each other nearby. A promise is only a claim. Ask spare. Reply lay only "
                     "with 2+ bandages, decline with no_spare or stay silent. If willing, pass valid "
                     "exchange to vigil.share. Drop one. Anyone may pick it up. Recheck costs. "
                     "Call for help with a landmark. Retract only your own cry. Approach with "
                     "vigil.navigate, place point and aid_receipt within 13 s."}
    if q.topic == "patrol":
        return {"dusk": clock.patrolDusk, "ringSeconds": clock.ringingSeconds,
                "briefingSeconds": clock.patrolBriefingSeconds, "releaseSeconds": clock.patrolReleaseSeconds,
                "rules": "An exceptional patrol bell can interrupt dusk. There is no debate or vote. "
                         "Recheck position when movement becomes available. Patrols last until dawn. "
                         "With bleeding you can still move more slowly. Use rescue with a bandage. "
                         "Unresolved bleeding at dawn endangers the village."}
    if q.topic == "order":
        order = v.work.order
        if not order.HasField("destination"):
            raise SkillError("no_order", "No order visible right now")
        return book.card(v.watch.trade, order.offer, order.stage)
    if q.topic == "profession":
        return book.trades[v.watch.trade].model_dump(exclude={"orders"})
    if q.topic == "item":
        row = next(i for i in book.items if i.id == q.item)
        effect = EFFECTS[q.item]
        if q.item == "Crossbow" and not v.watch.monster_removal_required:
            effect += " Stopping a changed monster twice wins."
        return {**row.model_dump(), "effect": effect, "owned": v.total(q.item),
                "offers": [{"operation": op, "index": i, **stock.model_dump(mode="json")}
                           for op, i, stock in book.source(q.item)]}
    if q.topic == "market":
        return {"location": "Day. Use vigil.market with item, operation and max_spend. Ask item for materials.",
                "coins": v.watch.coins, "reach": book.shopReach,
                "buy": {s.item: s.coins for s in book.shop}, "make": {s.item: s.coins for s in book.recipes}}
    if q.topic == "speech":
        return {"rules": f"Use vigil.say with voice and text. Local limit {speech.localLetters}. Walls block, "
                "obstacles reduce range. Whisper can be overheard nearby. "
                "An aside requires a single nearby target. Other addressed modes can be overheard. "
                "When wounded you can call. Changed forms cannot speak. "
                f"Council in discussion only, limit {speech.meetingLetters}. Omit target at council. "
                "Replace {name} with an exact public name. Questions and opinions are not sightings. "
                "Only the exact formalAccusation for another seat registers suspicion with residents. "
                "An informal opinion can reach travellers. Vote separately. "
                "No receipt reveals who listened. Only sight entries are direct observations.",
                "formalAccusation": FORMAL_ACCUSATION,
                "channels": list(v.watch.earshot.channels), "available": speaking_modes(v),
                "openings": {"open_floor": "Давайте обсуждать", "room_opinion": "Что думаете?",
                             "break_silence": "Почему все молчат?"},
                "examples": {"ask": "{name}, что ты видел?", "challenge": "{name}, откуда ты это знаешь?",
                             "ask_opinion": "{name}, кого подозреваешь?", "ask_basis": "{name}, почему?",
                             "accuse": "Думаю, что {name} — волк."},
                "canTurnCorners": [mode.id for mode in speech.voices if mode.canTurn],
                "pixels": {mode.id: mode.pixels for mode in speech.voices},
                "seconds": {mode.id: mode.seconds for mode in speech.voices} |
                           {"same_words": speech.repeatSeconds, "council": speech.meetingSeconds}}
    if q.topic == "council":
        return {"window": [book.bellStart, book.bellEnd], "discussionSeconds": v.discussion_seconds,
                "formalAccusation": FORMAL_ACCUSATION,
                "votingSeconds": book.votingSeconds, "cooldown": book.bellCooldown,
                "bellReach": clock.bellReach, "ringingSeconds": clock.ringingSeconds,
                "minimumVoteSeconds": clock.minimumVoteSeconds, "verdictSeconds": clock.verdictSeconds,
                "rules": f"Bell once per day. Public speech every {speech.meetingSeconds:g} s. Only others' seats or 0. "
                         "During discussion send formalAccusation with another seat's exact name to influence residents. "
                         "Each speaker's latest formal accusation counts once. Cast your private vote separately. "
                         "Voting can finish early after everyone votes. "
                         "The top total must beat white stones including missed votes. "
                         "Tied leaders above white are decided by lot. The monster wins when no villager remains alive. Reported ballots are unverified."}
    if q.topic == "night":
        return {"roosts": list(book.roosts), "flightSeconds": book.flightSeconds,
                "flightCooldown": book.flightCooldown, "roostReach": book.roostReach,
                "walkSpeed": book.walkSpeed, "changedSpeed": book.changedSpeed,
                "openRoosts": [site.index for site in v.nearby.sites if site.kind == "roost"]
                    if v.watch.role == "vampire" else [],
                "rules": f"Marked in human form collects 3 distinct runes. Transform at night from {clock.night:g}. "
                         "Werewolves see recent scent for 4.2 s. Vampires fly from one open roost to another. "
                         "Use vigil.travel for at most one flight. Use vigil.navigate to conserve it. "
                         "For manual flight choose a different open index and wait until fly is offered. "
                         f"No hand use while changed. Patrol can interrupt dusk. Night ends {clock.dawn:g}. "
                         "Visible targets can disappear. A changing form masks civilian identity."}
    if v.watch.monster_removal_required:
        rules = ("The village wins by exiling or killing the hidden monster. Orders earn resources and unlock routes. "
                 "Use a crossbow or snare to restrain the beast, then AshSeal in reach to kill. "
                 "Patrol wounds kill at dawn unless treated. Rescue civilians before dawn.")
    else:
        rules = (f"One hidden monster. Reach {book.watchWorkGoal} shared works including a field order. "
                 "Only village workers contribute. Rescue civilians before dawn. "
                 "Expel the monster once or stop it twice in changed form. Only the room resolves victory.")
    return {"watch": rules,
            "daySeconds": clock.daySeconds, "pockets": book.pockets, "ordersPerDay": book.dailyOrders,
            "trade": book.trades[v.watch.trade].id, "items": list(EFFECTS)}


class Consult(ActorSkill):
    async def execute(self, context, arguments):
        return Answer(topic=arguments.topic, card=rule_card(arguments, View.read(context)))


class MonitorInput(SkillModel):
    reason: Literal["safety", "cooldown", "council", "recovery", "nightfall", "supplies", "listening"]
    seconds: float = Field(ge=.2, le=40)
    parallel_voice: bool = False

    @model_validator(mode="after")
    def only_at_council(self):
        if self.parallel_voice and self.reason != "council":
            raise ValueError("A separate speech lane can cover council discussion only")
        return self


class Wake(SkillModel):
    reason: str
    signal: str
    seconds: float


def cues(v: View, *, parallel_voice=False):
    """Only actionable transitions. Neither gait, network traffic nor clock drift wake a monitor."""
    side = parallel_voice and v.phase == "discussion"
    return {
        "phase": boundary(v.watch), "owner": (v.watch.wounded, v.watch.bleeding, v.watch.out),
        "movement": v.watch.can_move, "available": tuple(
            k for k in v.watch.available if not side or k != pb.ACTION_KIND_SPEAK),
        "bench": v.work.workshop_cooldown > 0, "bell": v.watch.bell_open,
        "patients": frozenset(p.ref for p in v.nearby.people if p.wounded and identified(p.ref)),
        "danger": frozenset(p.ref for p in v.nearby.people if p.ref == BEAST),
        "close_threat": retreat.close(v),
        "speech": () if side else tuple((s.number, s.words) for s in v.council.seats if s.words),
        "heard": v.watch.earshot.recent[-1].number if not side and v.watch.earshot.recent else 0,
    }


class Monitor(ActorSkill):
    async def execute(self, context, arguments):
        start = context.now()
        before = View.read(context)
        initial = cues(before, parallel_voice=arguments.parallel_voice)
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
            current = cues(before, parallel_voice=arguments.parallel_voice)
            if key := next((k for k in initial if initial[k] != current[k]), None):
                signal = key
                break
        return Wake(reason=arguments.reason, signal=signal, seconds=context.now() - start)


def guidance_skills():
    def coherent(ctx):
        return View.read(ctx).phase != "ended"

    return (
        SkillDefinition("vigil.consult", "1.8.0", "Read a short rule card for this traveller. Controls lists "
                        "current operations, options lists valid buy, make, fly and vote indices, contacts lists "
                        "visible addressees. Use an exact item ID for item or offer. Offer checks shortages and space. "
                        "Outlook estimates other votes. Street shows a recent local invitation. "
                        "Companion checks your own acceptance of a walk.",
                        Question, Answer, Consult, READ, timeout_seconds=2, result_policy="session_only",
                        availability=coherent),
        SkillDefinition("vigil.monitor", "1.1.0", "Wait with an explicit reason and deadline. Wake earlier "
                        "on a change of injury, danger, speech, availability, cooldown or phase. Only set "
                        "parallel_voice for council when another lane handles speech during discussion.",
                        MonitorInput, Wake, Monitor, READ, timeout_seconds=42, result_policy="session_only",
                        availability=coherent),
    )
