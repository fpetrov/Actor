"""Bind a finite set of model choices to executable, legal Relay policies.

Only training states enter demonstration prompts. The anonymous critic table
comes from validation. Both choices and fitted values freeze before testing.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import random

from actor_autonomy import learning
from . import cognition, competition, racing, relay

STRATEGIES = {
    "option_q": ("Use duration-aware team return learned from exploratory races, "
                 "with a nearest-stock fallback for rare states.", None),
    "nearest": ("Each runner takes their cheapest needed supply regardless of partner.", racing.greedy),
    "joint": ("Compare feasible pairs by both costs, longest load and remaining demand balance. "
              "Respect a busy partner's reservation when possible.", racing.bid),
    "inverse": ("Identify the lowest combined cost and imbalance pair, then each "
                "runner takes the other kind.", racing.strategic_error),
}


def strategy(name, model):
    policy = STRATEGIES[name][1]
    return competition.Arm(name, lambda seed, stats: model.policy(seed=seed, strategic=policy))


def validation(model, seeds):
    out = {}
    for name in STRATEGIES:
        arm = strategy(name, model)
        points = Counter(competition.match(s, crew, "normal", arm, "bid")["points"]
                         for s in seeds for crew in (0, 1))
        out[name] = {"win": points[1], "draw": points[.5], "loss": points[0]}
    return out


def assignments(seeds, rng):
    """Balanced targets at eight distinct on-policy opening keys."""
    frames, seen = [], set()
    stock = list(seeds)
    rng.shuffle(stock)
    for seed in stock:
        game = relay.Relay(relay.Map(seed), coordination=(True, True))
        for i in rng.sample((0, 1), k=2):
            f = game.observe(i)
            key = racing.goal_key(f)
            if key not in seen and sum(racing.bid(g) == racing.bid(f) for g in frames) < 4:
                frames.append(f)
                seen.add(key)
                break
        if len(frames) == 8:
            return frames
    raise ValueError("Insufficient distinct opening bids in this training split")


def demonstrate(frame, rng):
    x = frame.facts
    def costs(prefix):
        return f'{x[prefix + "cost.oil"]}/{x[prefix + "cost.bread"]}'
    mine, other = costs(""), costs("partner.")
    first, second = (mine, other) if x["seat"] == 0 else (other, mine)
    question = (f'Oil/bread demand {x["need.oil"]}/{x["need.bread"]}. Costs for runner 0 are {first}, '
                f'runner 1 {second}. Assign one to each without exceeding demand. Minimize total cost '
                f'plus half the larger cost plus 0.8 times the absolute remaining demand difference. '
                f'Tie order OO, OB, BO, BB. What should runner {x["seat"]} take?')
    return cognition.item(rng, "demonstration", question, relay.GOODS, racing.bid(frame)[5:])


@dataclass(frozen=True)
class Guide:
    frames: list
    validation: dict
    planning_order: list
    critic_order: list
    tasks: list

    @classmethod
    def create(cls, cfg, model):
        rng = random.Random(cfg.seed + 931)
        frames = assignments(cfg.train.seeds, rng)
        decisions = [demonstrate(f, rng) for f in frames]
        rows = validation(model, cfg.validation.seeds)
        planning = rng.sample(list(STRATEGIES), k=len(STRATEGIES))
        critic = rng.sample(list(STRATEGIES), k=len(STRATEGIES))
        plan = cognition.Case("planner",
               "Both runners share a strategy. Deliver six supplies before a coordinating rival. "
               "Extra copies waste a trip. Paths are learned separately. Which contract policy would you deploy?",
               tuple(STRATEGIES[n][0] for n in planning), None)
        def performance(i):
            return 2 * rows[critic[i]]["win"] + rows[critic[i]]["draw"]
        # Training labels never use this answer. It is an independent sanity check.
        best = max(range(len(critic)), key=performance)
        critique = cognition.Case("critic",
            "Choose a checkpoint using these validation wins/draws/losses. Maximize one point per win plus "
            "half per draw. Break ties by the smallest candidate number.",
            tuple(f'{rows[n]["win"]}/{rows[n]["draw"]}/{rows[n]["loss"]} (candidate {i+1})'
                  for i, n in enumerate(critic)), best)
        return cls(frames, rows, planning, critic, [*decisions, plan, critique])

    def decode(self, cases, choices):
        cognition.grade(cases, choices)
        labels = learning.Imitation()
        selections = {}
        i = 0
        for k, answer in zip(cognition.public_batch(cases), cases, strict=True):
            index = cognition.LETTERS.index(choices[k])
            if answer.group == "demonstration":
                f = self.frames[i]
                i += 1
                action = "take." + answer.options[index]
                labels.teach(learning.Demonstration(racing.key(f), f.legal, action, "language"))
            elif answer.group in ("planner", "critic"):
                order = self.planning_order if answer.group == "planner" else self.critic_order
                original = self.tasks[-2 if answer.group == "planner" else -1]
                selections[answer.group] = order[original.options.index(answer.options[index])]
        if len(selections) != 2 or i != len(self.frames):
            raise ValueError("Incomplete strategic prompts")
        return selections, labels


def rotated(cases):
    """Rotate all options once, preserving the target's meaning."""
    return [replace(c, options=c.options[1:] + c.options[:1],
                    target=None if c.target is None else (c.target - 1) % len(c.options)) for c in cases]


def distilled(name, labels, model):
    def factory(seed, stats):
        objective = model.policy(seed=seed)
        def upper(frame):
            choice = labels.choose(racing.key(frame), frame.legal)
            stats["learned" if choice else "fallback"] += 1
            return choice or objective(frame)
        return model.policy(seed=seed, strategic=upper)
    return competition.Arm(name, factory)
