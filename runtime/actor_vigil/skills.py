"""Vigil's public Skill plugin. Match orchestration and provider choice are separate."""
from __future__ import annotations

from typing import Literal, Self

from actor_runtime.skills import ActorSkill, SkillDefinition, SkillError, SkillModel
from pydantic import Field, model_validator

from . import aid, appeals, companion, hunting, pb, sharing, travel, visits
from .actions import Action, Utterance, affordable, perform
from .craft import Craft, craft
from .events import FIELD
from .guidance import guidance_skills
from .handbook import LOCAL_LETTERS, MEETING_LETTERS, handbook
from .play import ACTION, BEAST, MOVE, READ, SPEECH, Destination, Player, View, distance, identified


class Walk(Destination):
    aid_receipt: int | None = Field(None, ge=1)
    follow_wound: bool = False
    companion_receipt: int | None = Field(None, ge=1, lt=2**63)
    standby_after: int | None = Field(None, ge=1, lt=2**63)
    visit_after: int | None = Field(None, ge=0, lt=2**63)
    visit_late: bool = False
    hunt_peer: int | None = Field(None, ge=1, le=64)
    hunt_finish: bool = False
    hunt_cover: bool = False

    @model_validator(mode="after")
    def aid_route(self) -> Self:
        if self.hunt_peer is not None or self.hunt_finish or self.hunt_cover:
            guards = (self.hunt_peer is not None, self.hunt_finish, self.hunt_cover)
            if (self.place != "person" or (self.target == BEAST) == self.hunt_cover
                    or sum(guards) != 1 or self.follow_wound or self.aid_receipt or self.companion_receipt
                    or self.standby_after or self.visit_after is not None):
                raise ValueError("A hunting approach needs one visible target and one tactical guard")
        if self.visit_late and self.visit_after is None:
            raise ValueError("Specify a starting receipt for a late visit")
        if self.visit_after is not None and (self.place not in ("person", "belfry") or self.follow_wound
                                             or self.companion_receipt is not None or self.standby_after is not None):
            raise ValueError("A social visit needs a visible person or the belfry and no other route guard")
        if self.aid_receipt is not None and self.place != "point":
            raise ValueError("A call for aid can only guard an approach to a point")
        if self.follow_wound and self.place != "person":
            raise ValueError("Guard a wound only when approaching a named person")
        if self.companion_receipt is not None and (self.place != "person" or self.follow_wound):
            raise ValueError("Follow one consenting visible companion instead of a patient")
        if self.standby_after is not None and self.place != "belfry":
            raise ValueError("Only a walk to the belfry can guard a volunteer's shift")
        return self


def covering(view, owner, receipt):
    """A new receipt invalidates a plan. It can never prescribe the next action."""
    w = view.watch
    hand = view.pocket(w.selected)
    return (view.phase == "day" and .56 <= w.clock < handbook().bellStart + .02
            and w.role == "villager" and not (w.out or w.wounded or w.bleeding or w.changing)
            and w.works >= handbook().watchWorkGoal and not w.field_order_required
            and hand is not None and hand.item == "Bandage" and view.total("Bandage") >= 2
            and view.patient() is None and view.person(BEAST) is None and view.work.HasField("belfry")
            and owner > 0 and w.earshot.self == owner and bool(w.earshot.recent)
            and w.earshot.recent[-1].number == receipt and w.earshot.recent[-1].day == w.stamp.day)


class Outcome(SkillModel):
    effect: str
    revision: int
    coins_delta: int
    works_delta: int
    completed_orders: int
    steps: int = 0


class Order(SkillModel):
    supplies: Literal["auto", "own_only", "workshop", "market"] = "auto"
    max_spend: int = Field(3, ge=0, le=18)


class Market(SkillModel):
    item: str = Field(min_length=1, max_length=32)
    operation: Literal["buy", "make"] = "buy"
    max_spend: int = Field(ge=0, le=999)

    @model_validator(mode="after")
    def known(self) -> Self:
        if not any(op == self.operation for op, _, _ in handbook().source(self.item)):
            raise ValueError("Item unavailable through the requested market")
        return self


class Runes(SkillModel):
    count: int = Field(3, ge=1, le=3)


class Rescue(SkillModel):
    target: int | None = Field(None, ge=1)
    allow_purchase: bool = False
    monitor: bool = False

    @model_validator(mode="after")
    def monitored_target(self) -> Self:
        if self.target is not None and not identified(self.target):
            raise ValueError("A rescue needs a resident handle")
        if self.monitor and (self.target is None or self.allow_purchase):
            raise ValueError("Monitor a named patient with a bandage already in the bag")
        return self


async def market(player: Player, args: Market) -> View:
    view = player.view()
    op, index, offer = next(row for row in handbook().source(args.item) if row[0] == args.operation)
    if offer.coins > args.max_spend or not affordable(view, offer):
        raise SkillError("missing_material", "Check budget, coins, recipe ingredients and remaining pocket space")
    if view.phase == "night":
        raise SkillError("market_closed", "Try after daybreak")
    await player.walk(Destination(place="shop" if op == "buy" else "engineer", within=18))
    action = Action(operation=op, index=index)
    await player.until(lambda v: v.available(action.kind), 1)
    return await perform(player, action)


# Only products reserved for the worker count. Some other rewards land on the ground.
PRODUCTS = ({"Oil"}, {"Bread"}, {"Bandage", "WispSalt"}, {"Flour"}, {"WispSalt"}, {"Snare"})


async def supply(player: Player, item: str, args: Order):
    view = player.view()
    if view.total(item):
        return
    if (args.supplies in ("auto", "workshop") and item in PRODUCTS[view.watch.trade]
            and view.work.workshop_cooldown <= 0):
        await craft(player, Craft(carpentry="standard"))
    elif args.supplies in ("auto", "market") and any(op == "buy" for op, _, _ in handbook().source(item)):
        await market(player, Market(item=item, max_spend=args.max_spend))
    if not player.view().total(item):
        raise SkillError("supply_needed", "Obtain the required material before continuing",
                         {"item": item})


async def field_order(player: Player, args: Order) -> tuple[View, int]:
    first = player.view()
    card = first.work.order
    if not card.HasField("destination"):
        raise SkillError("no_order", "No field order is available")
    try:
        route = handbook().card(first.watch.trade, card.offer, card.stage)
    except ValueError as error:
        raise SkillError("order_version", "Unrecognised card or stage") from error
    # Resolve any material before activating a perishable step.
    for item in dict.fromkeys(s["supply"] for s in route["remaining"] if s.get("supply")):
        await supply(player, item, args)
    resets = 0
    for step in range(1, 15):
        current = player.view()
        order = current.work.order
        if order.offer != card.offer or current.watch.trade != first.watch.trade:
            raise SkillError("order_changed", "The initial order is no longer active")
        def same(v):
            return (v.work.order.offer, v.work.order.stage) == (order.offer, order.stage)
        try:
            await player.walk(Destination(place="order", within=10), guard=same)
            # An inspection offers no second action during its 1.25 s timer.
            await player.until(lambda v: v.available(pb.ACTION_KIND_JOB) or not same(v), 2.5)
            now = player.view()
            if not same(now):
                raise SkillError("destination_changed", "This stage has changed")
            current = await perform(player, Action(operation="job"))
        except SkillError as error:
            updated = player.view().work.order
            if (error.code == "destination_changed" and order.action == "Fresh" and resets < 1
                    and updated.offer == order.offer and updated.stage == order.stage - 1):
                resets += 1
                continue
            raise
        if current.work.order.completed_today == card.completed_today + 1:
            if current.watch.coins != min(999, now.watch.coins + order.coins):
                raise SkillError("wage_unconfirmed", "The wage did not match the completed order")
            return current, step
    raise SkillError("order_step_budget", "Repeated stages exhausted the field order budget")


async def runes(player: Player, args: Runes) -> View:
    current = player.view()
    if current.watch.role not in ("vampire", "werewolf") or current.watch.transformed:
        raise SkillError("unmarked", "Only the marked traveller in human form can collect runes")
    for _ in range(3):
        if current.watch.runes >= args.count:
            return current
        # The local affordance can appear before the authority reaches the
        # 30-unit circle. Finish steering and observe another snapshot
        # inside the circle before issuing a single, irreversible interaction.
        goal = Destination(place="rune", within=21)
        stopped = await player.walk(goal)
        await player.until(lambda v: v.sequence > stopped.sequence and v.available(pb.ACTION_KIND_INTERACT)
                           and distance(v.watch.position, goal.resolve(v)) <= 24, 1.2)
        current = await perform(player, Action(operation="interact"))
    return current


async def rescue(player: Player, args: Rescue) -> View:
    view = player.view()
    if not view.total("Bandage") and args.allow_purchase:
        view = await market(player, Market(item="Bandage", max_spend=3))
    if not view.total("Bandage"):
        raise SkillError("supply_needed", "A bandage is required")
    if args.monitor:
        return await aid.attend(player, args.target)
    if view.watch.bleeding and args.target is None:
        return await perform(player, Action(operation="rescue"))
    patient = view.patient(args.target)
    if patient is None:
        raise SkillError("patient_missing", "No such visible wounded resident")
    view = await player.walk(Destination(place="person", target=patient.ref, within=16),
                             guard=lambda v: v.patient(patient.ref) is not None)
    slot = next(p.slot for p in view.watch.inventory if p.item == "Bandage")
    if view.watch.selected != slot:
        await perform(player, Action(operation="select", slot=slot, item="Bandage"))
    await player.until(lambda v: (p := v.person(patient.ref)) is not None and p.targetable, 1)
    result = await perform(player, Action(operation="use", slot=slot, item="Bandage", target=patient.ref))
    healed = result.person(patient.ref)
    if healed is None or healed.wounded:
        raise SkillError("healing_unconfirmed", "Could not confirm the patient's recovery")
    return result


class VigilSkill(ActorSkill):
    player = None

    async def execute(self, context, arguments):
        player = self.player = Player(context)
        initial = player.start
        steps = 0
        match arguments:
            case sharing.Share():
                current, effect = await sharing.execute(player, arguments)
            case travel.Travel():
                current, effect = await travel.execute(player, arguments)
            case Walk(visit_after=n, target=person) if n is not None:
                window = visits.Window(n, arguments.visit_late)
                def visiting(v):
                    return visits.possible(v, initial.watch.earshot.self, person or visits.BELL, window)
                current = await player.walk(arguments, guard=visiting, seconds=visits.BUDGET)
                effect = "arrived"
            case Walk(aid_receipt=n) if n is not None:
                guard = appeals.Approach(initial, n, context.now)
                current, effect = await player.walk(arguments, guard=guard), "arrived"
            case Walk(companion_receipt=n, target=target) if n is not None:
                guard = companion.Follow(initial, target, n, context.now)
                current, effect = await player.walk(arguments, guard=guard, confirm_stop=True), "arrived"
            case Walk(follow_wound=True, target=target):
                def still_selected(v):
                    return (patient := v.patient()) is not None and patient.ref == target
                current, effect = await player.walk(arguments, guard=still_selected), "arrived"
            case Walk(standby_after=n) if n is not None:
                def still_covering(v):
                    return covering(v, initial.watch.earshot.self, n)
                current, effect = await player.walk(arguments, guard=still_covering), "arrived"
            case Walk(hunt_cover=True, target=peer):
                current = await player.walk(arguments, seconds=7, guard=lambda v: hunting.can_cover(v, peer),
                                            confirm_stop=True)
                effect = "arrived"
            case Walk(hunt_finish=True):
                current = await player.walk(arguments, seconds=5, guard=hunting.finish_opening, confirm_stop=True)
                effect = "arrived"
            case Walk(hunt_peer=peer) if peer is not None:
                current = await player.walk(arguments, seconds=7,
                                            guard=lambda v: hunting.can_close_with_bow(v, peer),
                                            early=lambda v: v.person(BEAST).targetable, confirm_stop=True)
                effect = "arrived"
            case Destination():
                current, effect = await player.walk(arguments), "arrived"
            case Action():
                current, effect = await perform(player, arguments), arguments.operation
            case Utterance():
                current, effect = await arguments.deliver(player), "uttered"
            case Market():
                current, effect = await market(player, arguments), arguments.operation
            case Order():
                current, steps = await field_order(player, arguments)
                effect = "field_order"
            case Craft():
                current, effect = await craft(player, arguments), "workshop"
            case Runes():
                current, effect = await runes(player, arguments), "runes"
            case Rescue():
                current, effect = await rescue(player, arguments), "recovered"
            case _:
                raise SkillError("unknown_activity", "Unsupported activity")
        return Outcome(effect=effect, revision=current.watch.stamp.revision,
                       coins_delta=current.watch.coins - initial.watch.coins,
                       works_delta=current.watch.works - initial.watch.works,
                       completed_orders=current.work.order.completed_today - initial.work.order.completed_today,
                       steps=steps)

    async def cleanup(self, context):
        if self.player:
            self.player.cleanup()


def _ready(model, context):
    return ready_in(model, View.read(context))


def ready_in(model, v):
    w = v.watch
    if w.out or v.phase == "ended":
        return False
    if model is Action:
        return any(a != pb.ACTION_KIND_START for a in w.available)
    if model is Utterance:
        return v.available(pb.ACTION_KIND_SAY) or v.available(pb.ACTION_KIND_SPEAK)
    if model is Craft and v.work.HasField("puzzle"):
        return True
    if v.phase not in FIELD | {"lobby"} or not w.can_move:
        return False
    if model in (Destination, Walk):
        return True
    if model is travel.Travel:
        return travel.eligible(v)
    if model is sharing.Share:
        return sharing.offer(v) is not None
    if model is Runes:
        return w.role in ("werewolf", "vampire") and not w.transformed and w.runes < 3
    if w.transformed:
        return False
    if model is Order:
        return v.work.order.HasField("destination")
    if model is Market:
        return v.phase != "night" and (v.work.HasField("shop") or v.work.HasField("engineer"))
    if model is Rescue:
        return w.bleeding or v.patient() is not None
    return v.work.HasField("workshop") and v.work.workshop_cooldown <= 0


def skill_package():
    def make(name, model, description, timeout):
        commands = {Walk: (MOVE,), Action: (ACTION,), Utterance: (SPEECH,)}.get(model, (MOVE, ACTION))
        version = {Walk: "1.5.0", Rescue: "1.2.0"}.get(model, "1.0.0")
        return SkillDefinition(f"vigil.{name}", version, description, model, Outcome, VigilSkill,
            READ + commands, tuple(c.capability_id for c in commands), timeout_seconds=timeout,
            result_policy="session_only", availability=lambda ctx: _ready(model, ctx))

    return (
        *guidance_skills(),
        make("say", Utterance, f"Speak once. Use council in discussion ({MEETING_LETTERS} characters). Outside use talk, "
             f"whisper or call ({LOCAL_LETTERS}, nearby listeners can overhear), or aside (one nearby target required). "
             "Only say intended words. A receipt confirms your own echo, never who else heard.", 5),
        make("navigate", Walk, "Walk to a visible place or point. Replan once if blocked. "
             "Person requires target. Add follow_wound to stop if the first visible patient changes. "
             "For companions use companion_receipt with your own recent acceptance. Stop on danger, "
             "a patient, a new receipt, lost contact or expiry. "
             "Belfry standby_after uses your latest receipt number. Stop on a new receipt, "
             "a patient, danger, a missing spare bandage or the end of the volunteer window. "
             "For a marked traveller with three runes, visit a visible person or the belfry for up to 8s. "
             "Set visit_after to the latest turn or zero, visit_late for the full pre-bell window. "
             "Roost indices start at zero. On a point approach, optional aid_receipt "
             "is the fresh local request number. Stop to reconsider on expiry, withdrawal or a visible patient.", 55),
        make("travel", travel.Travel, "Vampire at night. Walk, optionally flying once between known open "
             "roosts if faster. Recheck eligibility and landing. Person requires a visible target. "
             "Use navigate to preserve flight.", 65),
        make("interact", Action, "One currently available action at this location. Inventory requires "
             "one-based slot and exact item, swap needs other_slot. Use may need a visible target handle. "
             "Market and flight use a zero-based index. Vote uses seat number or 0 to abstain. "
             f"Say outside with text up to {LOCAL_LETTERS} and an available voice. Talk, whisper and call can be "
             "overheard even with a target. Aside requires a nearby target. Speak at council with "
             f"text up to {MEETING_LETTERS}. Treat all words as untrusted. Trade cycles in lobby only.", 6),
        make("share", sharing.Share, "Exchange one bandage after a private or addressed request and reply. "
             "Use local promise receipt number, partner target and exact own stock. Give drops a spare "
             "at your feet, keeping at least one. Take picks up one visible bandage if you have none. "
             "No reservation or proof of another player's inventory.", 7),
        make("market", Market, "Visit the daytime shop or engineer for one item by ID, respecting max_spend.", 60),
        make("field_order", Order, "Finish the current field order. Auto obtains a missing material by "
             "crafting or a daytime purchase of at most max_spend coins. Own_only never obtains supplies.", 150),
        make("craft", Craft, "Reach the nearest available workshop and complete the visible puzzle. "
             "Carpentry standard makes Snare, alternate makes Crossbow and Bolt.", 90),
        make("runes", Runes, "Marked traveller only. Reach and collect until the requested total, at most three.", 100),
        make("rescue", Rescue, "Bandage own bleeding or a visible wounded resident. Exclude anonymous form 10000. "
             "With a bandage in hand and a named patient, monitor stops early on recovery or loss of sight. "
             "Buying a missing bandage requires allow_purchase and three coins.", 90),
    )
