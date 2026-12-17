"""Owner-scoped observations for the watch and a field-care alternative to Duties."""
from __future__ import annotations

from .handbook import handbook

from collections import Counter
from dataclasses import replace
import time

from actor_autonomy import Check
from actor_autonomy.director import Agenda, Director

from . import duties, hunting, jobs, retreat
from .duties import action, approach, interact, objective, use
from .play import distance, identified

POSTS = ("workshop", "shop", "engineer", "belfry")


def scoped(goal, key):
    return replace(goal, incident=key)


def refuge_from(v, threat):
    """Prefer a public post in the opposite direction to a visible threat.

    This compares endpoints. A path around buildings can still be unsafe.
    """
    pos = v.watch.position
    danger = distance(pos, threat)
    if danger > retreat.CLOSE:
        return ""
    viable = []
    for name in POSTS:
        if not v.work.HasField(name):
            continue
        pt = getattr(v.work, name)
        d = distance(pos, pt)
        delta = distance(threat, pt) - danger
        away = (pt.x - pos.x) * (pos.x - threat.x) + (pt.y - pos.y) * (pos.y - threat.y)
        if d > 130 and delta > 95 and away >= 0:
            viable.append((delta / d, name))
    return max(viable)[1] if viable else ""


class Outlook:
    """Remember visited posts and observed wounds. An unseen injury stays unresolved."""
    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self.origin = None
        self.last = -1
        self.wounds = Counter()
        self.open = set()
        self.visited = {}
        self.profile = Counter()
        self.escape = retreat.Escape()
        self.avoid = None
        self.review = 0
        self._previous = None
        self._features = {}

    def __call__(self, session):
        return self.observe(*jobs.read_view(session))

    def observe(self, frame, view):
        frame = duties.enrich(frame, view)
        if self.origin is None:
            self.origin = frame.boundary[:2]
        if self.origin != frame.boundary[:2] or frame.sequence < self.last:
            raise ValueError("A watch cannot cross owners or episodes")
        if frame.sequence != self.last:
            self._features = self.update(frame, view)
            self.last = frame.sequence
        return replace(frame, facts={**frame.facts, **self._features})

    def update(self, frame, v):
        x = frame.facts
        now = self.clock()
        pos = v.watch.position
        hostile = v.person(duties.BEAST)
        danger = distance(pos, hostile.at) if hostile is not None and x["danger"] else -1.
        if self._previous:
            since, statuses = self._previous
            for key in statuses:
                self.profile[key] += min(.5, max(0., now - since))
        conditions = {
            "mobile": x["can_move"], "wounded": x["wounded"], "patient_visible": x["patient"],
            "within_help": x["can.rescue"], "threat_close": 0 <= danger <= 120,
            "patrol": 0 <= x["near.patrol"] <= 110,
        }
        self._previous = (now, tuple(k for k, flag in conditions.items() if flag))
        for p in v.nearby.people:
            if not identified(p.ref):
                continue
            if p.wounded and p.ref not in self.open:
                self.wounds[p.ref] += 1
                self.open.add(p.ref)
                self.profile["injuries_seen"] += 1
            elif not p.wounded and p.ref in self.open:
                self.open.remove(p.ref)
                self.profile["recoveries_seen"] += 1
        patient = x["patient"]
        # Candidate posts are ordinary public destinations. No map-wide scan
        # or unseen character's position is used.
        posts = []
        for i, name in enumerate(POSTS):
            if not v.work.HasField(name):
                continue
            pt = getattr(v.work, name)
            d = distance(pos, pt)
            if d <= 240:
                self.visited[name] = now
            age = now - self.visited.get(name, now - 120)
            preference = (x["trade"] + i) % len(POSTS)
            posts.append((name, d, age, preference))
        refuge = refuge_from(v, hostile.at) if danger >= 0 else ""
        mobile = (v.phase == "night" and x["role"] == "villager" and x["can_move"] and not (
            x["out"] or x["wounded"] or x["bleeding"] or x["bench"] or x["busy"] or x["changing"]
            or x["can.rescue"] and x["item.bandage"] and patient))
        escape, review = self.escape.observe(v, now, danger, mobile)
        if review:
            self.review += 1
            self.profile["escape_reviews"] += 1
        if escape and self.escape.turn:
            refuge = ""
        if not mobile:
            self.avoid = None
        elif danger >= 0:
            # An old bearing can discourage immediate backtracking.
            # Never extrapolate a hidden traveller's position.
            self.avoid = (now, hostile.at)
        elif self.avoid and now - self.avoid[0] > 8:
            self.avoid = None
        unvisited = [(age - .03 * d + preference * 6, name) for name, d, age, preference in posts
                     if d > 320 and age > 35]
        scout = max(unvisited)[1] if unvisited else ""
        leg, post = None, ""
        if mobile and not escape and not patient:
            # Empty-handed travellers can still look for supplies and
            # companions. Use the same public posts as the survey.
            for _, name in sorted(unvisited, reverse=True):
                if leg := retreat.next_leg(pos, getattr(v.work, name), self.avoid[1] if self.avoid else None):
                    post = name
                    break
        if self.avoid:
            scout = ""
        return {"refuge": refuge, "survey": scout, "risk": round(danger), "visit_count": len(self.visited),
                "round_post": post, "round_x": leg[0] if leg else 0., "round_y": leg[1] if leg else 0.,
                "escape_x": escape[0] if escape else 0., "escape_y": escape[1] if escape else 0.,
                "escape_turn": self.escape.turn if escape else -1,
                "local_aid": bool(patient and not v.nearby.partial and x["patients"] == 1 and x["can.rescue"]),
                "patient_range": distance(pos, v.person(patient).at) if patient else -1.,
                "free": 5 - len(v.watch.inventory), "has_work": v.work.HasField("workshop"),
                "wound": f"patient.{patient}.{self.wounds[patient]}" if patient else "",
                "clue_close": v.work.bell_clue.HasField("at") and distance(pos, v.work.bell_clue.at) <= 32,
                "day_work_ready": v.work.workshop_cooldown <= 0}


class Keeper(duties.Duties):
    def __call__(self, frame):
        x = frame.facts
        agenda = super().__call__(frame)
        if (x["role"] != "villager" or x["out"] or x["phase"] not in ("day", "night")
                or x["bench"] or x["busy"] or x["changing"] or x["bleeding"]
                or x["wounded"] or not x["can_move"]):
            return agenda
        goals = [g for g in agenda.goals if g.name not in ("rescue", "rally", "respond")]
        if x["patient"] and x["item.bandage"]:
            # Rescue at hand can succeed even at a fire where a pocket cannot
            # stay selected. With several patients use an explicit handle.
            if not x["local_aid"] and x["patient_range"] > 23:
                step = approach("person", 18., target=x["patient"])
                guard = (Check(fact="wound", value=x["wound"]),) if x.get("review_approach") else ()
                aid = replace(objective("approach", 1, step, priority=88, prerequisite=guard),
                              watch_prerequisite=bool(guard))
            else:
                if x.get("monitor_aid"):
                    step = action("rescue", target=x["patient"], monitor=True)
                else:
                    step = interact("rescue") if x["local_aid"] else action("rescue", target=x["patient"])
                aid = objective("rescue", 1, step, priority=97)
            goals.append(scoped(aid, x["wound"]))
        defence = any(g.name == "defend" for g in goals) or (
            x.get("removal_rule") and x["item.crossbow"] and x["item.bolt"]
            and any(g.name == "equip" for g in goals))
        if x["phase"] == "night" and x.get("hunt_close"):
            target = approach("person", hunting.BOW_DISTANCE, target=duties.BEAST, hunt_peer=x["hunt_partner"])
            goals.append(scoped(objective("hunt_close", 8, target, priority=89, cooldown=2.),
                                f"partner.{x['hunt_partner']}"))
            defence = True
        if x["phase"] == "night" and x.get("hunt_cover") and x["active"] == "AshSeal":
            defence = True
        if x["refuge"] and not defence:
            goals.append(scoped(objective("shelter", 9, approach(x["refuge"], 36.),
                                          priority=93, cooldown=4.), x["refuge"]))
        if x.get("escape_turn", -1) >= 0 and not defence:
            step = approach("point", 21., x=x["escape_x"], y=x["escape_y"])
            goals.append(scoped(objective("evade", 8, step, priority=93),
                                f"turn.{x['escape_turn']}"))
        if x["phase"] == "day":
            self.prepare(x, goals)
        else:
            self.watch(x, goals)
            if x.get("hunt_weapon") and (x.get("hunt_agreement") or x.get("hunt_partner")):
                # Keep the weapon selected during a joint approach. Rescue and escape stay available.
                goals = [g for g in goals if g.name not in {"meal", "light", "collect", "salvage", "search",
                                                          "survey", "rounds"}]
        return Agenda(tuple(goals), "watch" if x["item.bandage"] else "no_kit", 3.)

    def prepare(self, x, goals):
        if x["clock"] >= .70 or (not x.get("removal_rule") and
                                  (x["need_field"] or x["works"] < handbook().watchWorkGoal)):
            return
        coins = x["coins"]
        if x["item.bandage"] == 1 and coins >= 3:
            goals.append(objective("reserve", 5.5, action("market", item="Bandage", max_spend=3)))
        if x["item.bandage"] and not x["item.oil"] and x["free"] and coins >= 2:
            goals.append(objective("lamp", 4, action("market", item="Oil", max_spend=2)))
        if (x["clock"] < .59 and x["has_work"] and x["day_work_ready"] and x["free"]
                and x["work_done"] == 0 and (not x["item.oil"] or x["item.bandage"] < 2)
                and x["trade"] in (0, 2, 4)):
            goals.append(objective("supplies", 3, action("craft"), cooldown=32.))

    def watch(self, x, goals):
        weapon = x.get("hunt_weapon")
        if weapon and not (x["danger"] or x["patient"]):
            if x["active"] != weapon and x["can.select"] and (x["clock"] < .89 or x.get("hunt_partner")):
                select = interact("select", item=weapon, slot=duties.pocket(x, weapon))
                goals.append(objective("equip_hunt", 4, select, priority=48, cooldown=3.))
            if x.get("hunt_agreement") and not x["bell_near"] and x["clock"] < .875:
                goals.append(objective("hunt_rendezvous", 7, approach("belfry", 29.), priority=46, cooldown=6.))
        if x.get("hunt_cover") and x["hunt_gap"] > 38:
            target = approach("person", 34., target=x["hunt_partner"], hunt_cover=True)
            goals.append(scoped(objective("hunt_cover", 4, target, priority=45, cooldown=3.),
                                f"partner.{x['hunt_partner']}"))
        if x["bell_clue"] == "wounded" and not x["patient"] and x["item.bandage"] and not x["clue_close"]:
            goals.append(objective("respond", 1, approach("bell_clue"), priority=70, cooldown=8.))
        if not x["danger"] and x["item.bread"] and not x["fed"] and (x["patient"] or x["survey"]):
            goals.append(objective("meal", 5, *use(x, "Bread"), cooldown=22.))
        if not x["item.bandage"]:
            if x["can.pickup"]:
                goals.append(objective("collect", 3, interact("pickup"), cooldown=2.))
            if x["can.salvage"]:
                goals.append(objective("salvage", 3, interact("salvage"), cooldown=2.))
            elif 28 < x["near.cache"] < 350 and not x["danger"]:
                goals.append(objective("search", 2, approach("cache"), interact("salvage"), cooldown=6.))
        if x["survey"] and not x["patient"] and x["item.bandage"] and not x["danger"]:
            goals.append(scoped(objective("survey", 1, approach(x["survey"], 40.), cooldown=35.), x["survey"]))
        elif x.get("round_post") and not x.get("heard_request"):
            step = approach("point", 28., x=x["round_x"], y=x["round_y"])
            goals.append(scoped(objective("rounds", 1, step, priority=4), x["round_post"]))


def urgency(frame):
    x = frame.facts
    if x["role"] == "villager" and not x["bleeding"]:
        if x["local_aid"]:
            return 97
        if x.get("seal_approach") and x["item.ashseal"]:
            return 94
        if (x["refuge"] or x.get("escape_turn", -1) >= 0) and not (x["can.use"] and x["in_reach"]):
            return 93
        if x["patient"] and x["item.bandage"]:
            # Falling through to Duties would turn a postponed walk into
            # an urgent treatment, interrupting the current job.
            return 0 if x.get("warning_hold") else 88
    return duties.urgency(frame)


def wake(frame):
    x = frame.facts
    return duties.wake(frame), x["survey"], x["refuge"], x["wound"], x.get("escape_turn", -1)


def controller(session, *, convene=False, select=None, record=None, advice=None, renew_routes=False):
    outlook = Outlook()
    driver = Director(duties.controller_port(session, outlook), Keeper(convene=convene),
                      wake=wake, urgency=urgency, select=select, record=record, advice=advice,
                      renewable=("vigil.navigate",) if renew_routes else ())
    return driver, outlook
