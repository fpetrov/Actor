"""Vigil objectives for the portable director, derived only from one guest."""
from __future__ import annotations

from dataclasses import replace

from actor_autonomy import Call, Check, Frame, Invoke, Recipe
from actor_autonomy.director import Agenda, Director, Goal
from actor_runtime.job_port import SkillPort
from actor_runtime.skills import SkillRegistry, SkillScheduler

from . import hunting, jobs, travel
from .actions import affordable
from .handbook import handbook
from .play import BEAST, View, distance
from .supplies import Bag


def read(session) -> Frame:
    return enrich(*jobs.read_view(session))


def equipment_offer(view: View):
    """Choose one purchasable step towards the team's combat equipment."""
    w = view.watch
    bag = Bag.read(w)
    book = handbook()

    def offer(item, operation):
        return next((rule for op, _, rule in book.source(item) if op == operation), None)

    def legal(item, operation):
        rule = offer(item, operation)
        counter = "engineer" if operation == "make" else "shop"
        if rule and view.work.HasField(counter) and affordable(view, rule, bag=bag):
            return item, operation, rule.coins
        return "", "", 0

    def prepare(item):
        if (crafted := legal(item, "make"))[0]:
            return crafted
        if view.work.HasField("shop") and view.work.HasField("engineer"):
            recipe = offer(item, "make")
            needed = [(part.item, part.count - bag.total(part.item)) for part in recipe.ingredients
                      if part.count > bag.total(part.item)]
            cost, stocked = recipe.coins, bag
            for material, count in needed:
                stock = offer(material, "buy")
                cost += stock.coins * count
                for _ in range(count):
                    if stocked is not None:
                        stocked = stocked.trade(stock)
            if needed and cost <= w.coins and stocked and stocked.trade(recipe):
                return legal(needed[0][0], "buy")
        return legal(item, "buy")

    if bag.total("Crossbow") and not bag.total("Bolt"):
        crafted = legal("Bolt", "make")
        supply = crafted if crafted[0] else legal("Bolt", "buy")
        if supply[0]:
            return supply
    if not bag.total("AshSeal") and (bag.total("SilverDust") or w.coins >= 15):
        if (seal := prepare("AshSeal"))[0]:
            return seal
    if not bag.total("Crossbow") and (w.trade == 5 or bag.total("Copper")):
        return prepare("Crossbow")
    return "", "", 0


def enrich(frame: Frame, v: View) -> Frame:
    w, around, council = v.watch, v.nearby, v.council
    # Nearest-first ordering is part of this adapter. No agency, mark or
    # persistent identity is inferred from a profession or an appearance.
    targets = sorted(v.prey(),
                     key=lambda p: distance(p.at, w.position))
    nearest = targets[0] if targets else None
    transfer = False
    if ("vigil.travel" in frame.legal and not w.lunge_cooldown
            and (nearest is not None or v.work.HasField("belfry"))):
        goal = (travel.Travel(place="person", target=nearest.ref, within=10.) if nearest is not None
                else travel.Travel(place="belfry", within=18.))
        transfer = travel.plan(v, goal) is not None
    beast = v.person(BEAST)
    patient = v.patient()
    seal_range = next(i.focusRadius for i in handbook().items if i.id == "AshSeal")
    seal_distance = distance(w.position, beast.at) if beast and not beast.flying else None
    gear = (equipment_offer(v) if w.monster_removal_required and w.role == "villager"
            and v.phase == "day" and w.clock < .64 else ("", "", 0))
    weapon = hunting.equipped_for_hunt(v)
    partner = hunting.visible_partner(v, weapon) if v.phase == "night" else None
    facts = dict(frame.facts)
    facts.update({
        "hunt_weapon": weapon,
        "hunt_partner": partner.ref if partner else 0,
        "hunt_close": partner is not None and hunting.can_close_with_bow(v, partner.ref)
                      and not beast.targetable and seal_distance > hunting.BOW_DISTANCE,
        "hunt_cover": partner is not None and hunting.can_cover(v, partner.ref),
        "hunt_gap": distance(w.position, partner.at) if partner else 0.,
        "need_field": w.field_order_required, "changing": w.changing,
        "removal_rule": w.monster_removal_required, "order_available": v.work.order.HasField("destination"),
        "seal_reach": seal_distance is not None and seal_distance <= seal_range,
        "seal_approach": seal_distance is not None and seal_range < seal_distance and hunting.finish_opening(v),
        "gear_item": gear[0], "gear_operation": gear[1], "gear_cost": gear[2],
        "cooling": w.lunge_cooldown > 0, "busy": w.flight_remaining > 0,
        "can_travel": transfer,
        "work_done": v.work.workshop_orders, "voted": council.voted, "council": council.self,
        "bell_clue": v.work.bell_clue.kind,
        "bell_near": v.work.HasField("belfry") and distance(w.position, v.work.belfry) <= 30,
        "visible": len(targets), "patient": patient.ref if patient else 0,
        "closest": nearest.ref if nearest else 0,
        "close": nearest is not None and distance(w.position, nearest.at) <= 15,
        "danger": beast is not None and not beast.flying and not beast.restrained and not beast.wounded,
        "in_reach": beast is not None and beast.targetable,
        "active": v.pocket(w.selected).item if v.pocket(w.selected) else "",
        "alert": w.marked > 0 or w.dazzled > 0,
    })
    for kind in ("cache", "pickup", "fire", "torch", "paw", "patrol", "rune"):
        points = [s.at for s in around.sites if s.kind == kind]
        facts["near." + kind] = min((round(distance(w.position, p)) for p in points), default=-1)
    return replace(frame, facts=facts)


def controller_port(session, project=read, *, scheduler=None):
    if scheduler is None:
        scheduler = SkillScheduler(session, SkillRegistry.discover())
    if scheduler.session is not session:
        raise ValueError("Skill scheduler belongs to another session")
    return SkillPort(scheduler, operations=tuple(jobs.MODELS), project=project,
                     verify=jobs.verify, progress=jobs.progress)


def action(skill, **kwargs):
    return Call(action=Invoke(name="vigil." + skill, arguments=kwargs), timeout=150., stall=12.)


def interact(operation, **kwargs):
    return action("interact", operation=operation, **kwargs)


def objective(name, utility, *steps, priority=10, cooldown=0., prerequisite=(), goal=(), interrupt_floor=None):
    return Goal(Recipe(name=name, steps=steps, prerequisite=prerequisite, goal=goal, lifetime=160.),
                utility, priority, cooldown, interrupt_floor=interrupt_floor)


def approach(place, within=18., **kwargs):
    return action("navigate", place=place, within=within, **kwargs)


def pocket(x, item):
    return next((i for i in range(1, 6) if x["pocket." + str(i)] == item), None)


def use(x, item, **kwargs):
    slot = pocket(x, item)
    steps = []
    if x["selected"] != slot:
        steps.append(interact("select", item=item, slot=slot))
    steps.append(interact("use", item=item, slot=slot, **kwargs))
    return tuple(steps)


def wake(frame):
    x = frame.facts
    return (frame.legal, x["can_move"], x["bench"], x["changing"], x["danger"], x["visible"],
            x["patient"], x["closest"], x["in_reach"], x["cooling"], x["busy"], x["bell"],
            x["bell_near"], x["works"], x["bleeding"], x["runes"], x["bell_clue"],
            int(x["clock"] * 30), tuple(k for k, v in x.items() if k.startswith("can.") and v))


def urgency(frame):
    x = frame.facts
    if x["bleeding"] and x["can.rescue"]:
        return 100
    if x.get("removal_rule") and x.get("seal_reach") and x["item.ashseal"] and (
            x["active"] != "AshSeal" or x["in_reach"] and x["can.use"]):
        return 96
    if x.get("seal_approach") and x["item.ashseal"]:
        return 94
    if x["role"] == "villager" and x["patient"] and x["item.bandage"]:
        return 90
    if x["night_form"] and x["can.interact"] and not x["cooling"]:
        return 80
    if x["danger"] and (x["item.sunpowder"] or x["item.crossbow"] and x["item.bolt"]):
        return 75
    return 0


def call_council(x):
    call = objective("convene", 1, interact("ring"), priority=60)
    return replace(call, transition=(Check(fact="called_by_self", value=True),
                                     Check(fact="day", value=x["day"]),
                                     Check(fact="revision", test="gt", value=x["revision"])))


class Duties:
    def __init__(self, *, convene=False):
        self.convene = convene

    def __call__(self, frame):
        x = frame.facts
        if x["out"] or x["changing"] or x["busy"]:
            return Agenda((), "recovery", 3.)
        if x["phase"] in ("discussion", "voting"):
            return self.council(frame)
        if x["phase"] not in ("day", "night"):
            return Agenda((), "ceremony", 5.)
        if x["bleeding"] and x["can.rescue"] and x["item.bandage"]:
            recover = objective("recover", 1, interact("rescue"), priority=100)
            # Clearing the wound changes generation and revokes the old
            # actuator. Count only a matched observation, never a retry.
            if x["wounded"]:
                recover = replace(recover, transition=(
                    Check(fact="day", value=x["day"]), Check(fact="phase", value=x["phase"]),
                    Check(fact="revision", test="gt", value=x["revision"]),
                    Check(fact="out", value=False), Check(fact="wounded", value=False),
                    Check(fact="bleeding", value=False),
                    Check(fact="item.bandage", value=x["item.bandage"] - 1)))
            return Agenda((recover,), "recovery")
        if x["bench"]:
            return Agenda((objective("finish", 1, action("craft"), priority=70),), "workbench")
        if not x["can_move"] or x["wounded"]:
            return Agenda((), "recovery", 3.)
        goals = []
        marked = x["role"] in ("werewolf", "vampire")
        if marked:
            self.marked(x, goals)
        else:
            self.resident(x, goals)
        if x["phase"] == "day" and not x["night_form"]:
            self.day(x, goals, marked)
        return Agenda(tuple(goals), "nightfall" if marked and not x["night_form"] else "lookout", 4.)

    def council(self, frame):
        x = frame.facts
        goals = []
        if x["can.vote"] and x["council"] and not x["voted"]:
            goals.append(objective("vote", 1, interact("vote", index=0), priority=100))
        if x["can.speak"] and x["council"] and x["item.bandage"]:
            goals.append(objective("pledge", 1, interact("speak", text="У меня есть повязка. Зовите, если найдёте раненого."),
                                   cooldown=60.))
        return Agenda(tuple(goals), "council", 10.)

    def marked(self, x, goals):
        if x["night_form"]:
            movement = "travel" if x.get("can_travel") else "navigate"
            if x["can.interact"] and not x["cooling"]:
                goals.append(objective("lunge", 1, interact("interact"), priority=85, cooldown=.5))
            elif x["closest"] and (not x["cooling"] or not x["close"]):
                target = x["closest"]
                step = action(movement, place="person", within=4. if x["close"] else 10., target=target)
                hunt = objective("pursue", 9, step, cooldown=.4)
                goals.append(replace(hunt, incident=f"prey.{target}"))
            elif not x["cooling"] and not x["visible"] and not x["bell_near"]:
                goals.append(objective("seek", 2, action(movement, place="belfry", within=18.), cooldown=8.))
        elif x["can.transform"]:
            goals.append(objective("change", 1, interact("transform"), priority=80))
        elif x["runes"] < 3 and x["near.rune"] >= 0:
            goals.append(objective("attune", 12, action("runes"), priority=40))

    def resident(self, x, goals):
        if x["patient"] and x["item.bandage"]:
            goals.append(objective("rescue", 1, action("rescue", target=x["patient"]), priority=90))
        if x.get("removal_rule") and x["item.ashseal"]:
            if x["seal_reach"]:
                if x["active"] != "AshSeal":
                    goals.append(objective("equip_seal", 1, interact("select", item="AshSeal",
                                           slot=pocket(x, "AshSeal")), priority=96))
                elif x["in_reach"] and x["can.use"]:
                    goals.append(objective("seal_monster", 1, *use(x, "AshSeal", target=BEAST), priority=96))
                if any(g.priority == 96 for g in goals):
                    return
            elif x["seal_approach"]:
                goals.append(objective("approach_restrained_monster", 8,
                                       approach("person", 18., target=BEAST, hunt_finish=True),
                                       priority=94, cooldown=2.))
        if x["danger"]:
            for item in ("Crossbow", "SunPowder") if x.get("removal_rule") else ("SunPowder", "Crossbow"):
                if not pocket(x, item) or item == "Crossbow" and not x["item.bolt"]:
                    continue
                if x["active"] != item:
                    goals.append(objective("equip", 1, interact("select", item=item, slot=pocket(x, item)),
                                           priority=75))
                elif x["in_reach"] and x["can.use"]:
                    goals.append(objective("defend", 1, *use(x, item, target=BEAST), priority=75, cooldown=1.))
                break
        if x["phase"] == "night":
            if x["bell_clue"] == "wounded" and x["item.bandage"] and not x["patient"]:
                goals.append(objective("respond", 8, approach("bell_clue"), cooldown=12.))
            if x["near.torch"] > 28 and x["item.oil"] and not x["danger"]:
                goals.append(objective("light", 4, approach("torch"), *use(x, "Oil"), cooldown=2.))
            if 0 < x["near.torch"] <= 28 and x["item.oil"]:
                goals.append(objective("light", 4, *use(x, "Oil"), cooldown=2.))
            if not x["bell_near"] and x["near.fire"] < 0 and not x["danger"] and x["item.bandage"]:
                goals.append(objective("rally", 2, approach("belfry"), cooldown=10.))

    def day(self, x, goals, marked):
        clock = x["clock"]
        if not marked and self.convene and .56 <= clock < handbook().bellEnd:
            if x["can.ring"]:
                goals.append(call_council(x))
            elif not x["bell_near"]:
                goals.append(objective("assemble", 1, approach("belfry"), priority=50))
            else:
                return
        if clock > .72:
            return
        if not marked and x.get("removal_rule"):
            if x["gear_item"]:
                name = "craft_equipment" if x["gear_operation"] == "make" else "buy_equipment"
                goals.append(objective(name, 12, action("market", item=x["gear_item"],
                                       operation=x["gear_operation"], max_spend=x["gear_cost"])))
            if x["order_available"] and x["orders"] < handbook().dailyOrders:
                goals.append(objective("order", 9 if x["trade"] == 5 else 7, action("field_order")))
            if x["coins"] < 12 and x.get("work_done", 0) == 0:
                goals.append(objective("craft", 5, action("craft"), cooldown=12.))
        elif not marked and x["works"] < handbook().watchWorkGoal:
            value = 10 if x["need_field"] or x["trade"] % 2 == 0 else 7
            goals.append(objective("order", value, action("field_order")))
            if not x["need_field"]:
                goals.append(objective("craft", 8, action("craft")))
        if not marked and not x["item.bandage"]:
            if x["coins"] >= 3:
                goals.append(objective("provision", 6, action("market", item="Bandage", max_spend=3)))
            elif clock < .64:
                goals.append(objective("earn", 5, action("craft"), cooldown=3.))
        if marked and clock < .56 and x["coins"] < 5:
            goals.append(objective("cover", 4, action("craft")))
        if x["can.salvage"]:
            goals.append(objective("salvage", 5, interact("salvage"), cooldown=2.))
        elif 24 < x["near.cache"] < 280 and clock < .57:
            goals.append(objective("search", 2, approach("cache"), interact("salvage"), cooldown=5.))
        if x["can.pickup"]:
            goals.append(objective("collect", 3, interact("pickup"), cooldown=1.))


def director(session, *, convene=False, select=None, advice=None, record=None):
    return Director(controller_port(session), Duties(convene=convene), wake=wake, urgency=urgency,
                    select=select, advice=advice, record=record)
