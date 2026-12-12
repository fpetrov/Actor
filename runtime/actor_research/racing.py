"""Relay tactical encoders, isolated credit paths, bidding and paired play."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import random

from actor_autonomy import Frame
from actor_autonomy.learning import Credit, Demonstration, Experience, Imitation, Values

from .relay import CONTRACTS, GOODS, Map, PATHS, Relay, Transition, draw


def sign(x):
    return (x > 0) - (x < 0)


def goal_key(f: Frame):
    x = f.facts
    bids = x["cost.oil"] - x["cost.bread"]
    balance = max(-2, min(2, x["need.oil"] - x["need.bread"]))
    ally = x.get("partner.reserved", "silent")
    if "partner.cost.oil" in x:
        ally = "joint" + str(sign(bids - x["partner.cost.oil"] + x["partner.cost.bread"]))
    return f"goal:{x['role']}:{balance}:{sign(bids)}:{ally}"


def route_key(f: Frame):
    x = f.facts
    return f"route:{x['cargo']}:{x['stage']}:{int(x['storm'])}"


def key(f: Frame):
    x = f.facts
    if x["stage"] == "home":
        return goal_key(f)
    if x["stage"] in ("outbound", "inbound"):
        return route_key(f)
    return f"work:{x['cargo']}:{x['stage']}:{x['role']}"


def greedy(f: Frame):
    """Closest supply and shortest nominal path. No forecasts or teammate coordination."""
    if f.legal == PATHS:
        return "express"
    if f.facts["stage"] == "home":
        return min(f.legal, key=lambda a: f.facts["cost." + a[5:]])
    return f.legal[0]


def weather(f: Frame):
    return "shelter" if f.legal == PATHS and f.facts["storm"] else greedy(f)


def bid(f: Frame):
    """Dispatch two simultaneous couriers from public demand and explicit crew bids."""
    if len(f.legal) == 1 or f.facts["stage"] != "home":
        return weather(f)
    x = f.facts
    remaining = {g: x["need." + g] - int(x.get("partner.reserved") == g) for g in GOODS}
    if "partner.cost.oil" not in x:
        return "take." + min((g for g in GOODS if remaining[g] > 0),
                             key=lambda g: x["cost." + g] - .8 * remaining[g])
    side = x["seat"]
    bids = [["cost.", "partner.cost."], ["partner.cost.", "cost."]][side]

    def cost(pair):
        # Both seats reconstruct the same optimization in crew index order.
        work = [x[bids[i] + pair[i]] for i in range(2)]
        imbalance = abs(remaining["oil"] - pair.count("oil") - remaining["bread"] + pair.count("bread"))
        return sum(work) + .5 * max(work) + .8 * imbalance

    pairs = [(a, b) for a in GOODS for b in GOODS if a != b or remaining[a] >= 2]
    return "take." + min(pairs, key=cost)[side]


def opposite(f: Frame):
    if len(f.legal) == 1:
        return f.legal[0]
    return next(a for a in f.legal if a != bid(f))


def strategic_error(f: Frame):
    return opposite(f) if f.facts["stage"] == "home" else weather(f)


def random_policy(seed):
    rng = random.Random(seed)
    return lambda frame: rng.choice(frame.legal)


def utility(frame):
    return {"win": 1., "loss": -1., "draw": 0., None: None}[frame.outcome]


def samples(trips: list[Transition], *, hierarchical=True) -> list[Experience]:
    """Option utility belongs to contract selection. Path quality belongs to the courier.

    A truncated interval is never labelled as a failed delivery. Flat Q sees
    the identical decisions and feature encoder, one step at a time.
    """
    result = []
    for i, transition in enumerate(trips):
        start, action = transition.before, transition.action
        if ((i and trips[i - 1].after != start) or start.boundary != transition.after.boundary
                or transition.ticks != transition.after.sequence - start.sequence):
            raise ValueError("Unexpected gap or mixed owner in episode")
        if hierarchical and action in PATHS:
            # This local speed task ends at the next waypoint. If the match
            # ended during travel we did not observe the full segment cost.
            observed = transition.after.facts["stage"] != start.facts["stage"]
            result.append(Experience(key(start), start.legal, action, transition.ticks, 0.,
                status="terminated" if observed else "truncated", outcome=0. if observed else None))
            continue
        if hierarchical and action not in CONTRACTS:
            continue
        last = i
        if hierarchical:
            while (last + 1 < len(trips) and trips[last].after.status == "playing"
                   and trips[last].after.facts["stage"] != "home"):
                last += 1
        end = trips[last].after
        ticks = end.sequence - start.sequence
        credit = end.facts["delivered"] - start.facts["delivered"]
        credit -= .8 * (end.facts["wasted"] - start.facts["wasted"])
        if hierarchical and end.status == "playing" and end.facts["stage"] != "home":
            result.append(Experience(key(start), start.legal, action, ticks, credit, status="truncated"))
        elif end.status == "playing":
            result.append(Experience(key(start), start.legal, action, ticks, credit,
                                     next_key=key(end), next_legal=end.legal))
        else:
            result.append(Experience(key(start), start.legal, action, ticks, credit,
                                     status=end.status, outcome=utility(end)))
    return result


def seats(race):
    return [[transition for actor, transition in race.history if actor == i] for i in range(4)]


@dataclass
class Learner:
    high: Values
    low: Values
    hierarchical: bool

    @classmethod
    def create(cls, *, hierarchical=True, support=1):
        return cls(Values(Credit(gamma=.97, tick_cost=.035, outcome_weight=1.5), min_support=support),
                   Values(Credit(gamma=1, tick_cost=1, outcome_weight=0), min_support=support), hierarchical)

    def fit(self, data):
        low, high = [], []
        for row in data:
            (low if self.hierarchical and row.action in PATHS else high).append(row)
        self.high.fit(high, passes=8)
        self.low.fit(low, passes=1)
        return self

    def update(self, trips):
        for sample in reversed(samples(trips, hierarchical=self.hierarchical)):
            table = self.low if self.hierarchical and sample.action in PATHS else self.high
            table.update(sample)

    def policy(self, *, epsilon=0., seed=0, strategic=None, stats=None):
        rng = random.Random(seed)

        def decide(f):
            if len(f.legal) == 1:
                return f.legal[0]
            if strategic is not None and f.facts["stage"] == "home":
                return strategic(f)
            table = self.low if self.hierarchical and f.legal == PATHS else self.high
            action = table.choose(key(f), f.legal, epsilon=epsilon, rng=rng)
            if stats is not None:
                stats["learned" if action else "fallback"] += 1
            return action or greedy(f)

        return decide

    def export(self):
        return {"hierarchical": self.hierarchical, "high": self.high.export(), "low": self.low.export()}

    @classmethod
    def restore(cls, data):
        if (type(data) is not dict or set(data) != {"hierarchical", "high", "low"}
                or type(data["hierarchical"]) is not bool):
            raise ValueError("Unknown Relay policy shape")
        return cls(Values.restore(data["high"]), Values.restore(data["low"]), data["hierarchical"])


def imitation_policy(model: Imitation):
    def policy(f):
        return model.choose(key(f), f.legal) or greedy(f)
    return policy


def exploratory(seed: int):
    rng = random.Random(seed)
    return lambda f: rng.choice(f.legal) if rng.random() < .52 else bid(f)


def learn_offline(seeds):
    imitation = Imitation()
    flat, hierarchy = [], []
    counts = Counter()
    for seed in seeds:
        # All methods train on the same visited states. Labels are separate
        # demonstrations from a legal teacher at those states.
        policies = tuple(exploratory(draw(seed, 30, i)) for i in range(4))
        race = Relay(Map(seed), coordination=(True, False)).play(policies)
        counts["matches"] += 1
        counts["ticks"] += race.tick
        counts["actions"] += len(race.history)
        for trajectory in seats(race):
            for t in trajectory:
                f = t.before
                if len(f.legal) > 1:
                    imitation.teach(Demonstration(key(f), f.legal, bid(f), "rule_teacher"))
            flat.extend(samples(trajectory, hierarchical=False))
            hierarchy.extend(samples(trajectory))
    counts["labels"] = sum(imitation.sources.values())
    counts["flat_intervals"] = len(flat)
    counts["option_and_route_intervals"] = len(hierarchy)
    return (imitation, Learner.create(hierarchical=False, support=3).fit(flat),
            Learner.create(support=3).fit(hierarchy), counts)


def learn_online(seeds, *, self_play: bool, checkpoints=()):
    """A shared crew policy. Freeze weights until all four agents finish the race."""
    from copy import deepcopy
    model = Learner.create()
    pool = [bid, weather, greedy]
    saved = {}
    counts = Counter()
    for n, seed in enumerate(seeds, 1):
        home = n % 2
        partner = n % 3 != 0
        rival = pool[draw(seed, 32) % len(pool)] if self_play else bid
        epsilon = max(.08, .55 / (1 + n / 100))
        policies = tuple(model.policy(epsilon=epsilon, seed=draw(seed, 31, i)) if i // 2 == home
                         else rival for i in range(4))
        race = Relay(Map(seed), coordination=(partner, partner)).play(policies)
        for i, trajectory in enumerate(seats(race)):
            if i // 2 == home:
                model.update(trajectory)
                counts["learner_actions"] += len(trajectory)
        counts["ticks"] += race.tick
        counts["matches"] += 1
        if self_play and n % 20 == 0:
            pool.append(deepcopy(model).policy())
            if len(pool) > 10:
                del pool[3]
        if n in checkpoints:
            saved[n] = deepcopy(model)
    return model, saved, counts


class AdaptiveRoute:
    """Infer a possible forecast change from this courier's own completed express trips."""
    def __init__(self):
        self.last = None
        self.prior = [1 / 3] * 3  # normal, reversed, dry

    def __call__(self, frame):
        if self.last:
            if self.last.boundary != frame.boundary or frame.sequence <= self.last.sequence:
                raise ValueError("Keep one route estimator per owner and episode")
            delayed = frame.facts["delays"] > self.last.facts["delays"]
            likelihood = self.chances(self.last)
            posterior = [p * (q if delayed else 1 - q) for p, q in zip(self.prior, likelihood)]
            self.prior = [p / sum(posterior) for p in posterior]
            self.last = None
        if frame.legal != PATHS:
            return bid(frame)
        risk = sum(p * q for p, q in zip(self.prior, self.chances(frame)))
        x = frame.facts
        delay = 4 if (x["cargo"] == "bread") == (x["stage"] == "inbound") else 2
        if risk * delay > 1:
            return "shelter"
        self.last = frame
        return "express"

    @staticmethod
    def chances(frame):
        return [.72, .08, 0.] if frame.facts["storm"] else [.08, .72, 0.]
