"""Social policy learning over finite intentions with held-out room support."""
from __future__ import annotations

from collections import Counter, defaultdict
import random

from actor_autonomy.learning import Credit, Demonstration, Experience, Imitation, Values
from .counsel import Counsel, SITUATIONS

SPEC = "vigil.intentions.v1"
Q_MODES = ("q", "q_speech", "q_ballot", "hybrid")
MODES = ("rules", "explore", "random", "ensemble", *Q_MODES)
CREDIT = Credit(gamma=1., tick_cost=0., outcome_weight=1.)


def allowed(key, labels):
    return (key in SITUATIONS and len(labels) == len(SITUATIONS[key].actions)
            and set(labels) == set(SITUATIONS[key].actions))


def teach(policies):
    """A supervised vote per public situation and provider, never a Q reward."""
    votes = Imitation()
    for source, labels in policies.items():
        if set(labels) != set(SITUATIONS):
            raise ValueError("A teacher must answer the complete set")
        for key, label in labels.items():
            votes.teach(Demonstration(key, SITUATIONS[key].actions, label, source))
    return votes


def trajectory(player, culprit):
    """Called by the evaluator only after a complete server result.

    One action interval per decision. Correct civilian *executed* votes
    receive 0.25, wrong ones -0.25. Abstaining earns no vote credit.
    Unconfirmed sends incur a small cost. The final team result dominates.
    """
    end = player["summary"]
    if end["result"] not in ("village", "monster") or end["role"] not in ("villager", "vampire", "werewolf"):
        raise ValueError("An incomplete game cannot teach social actions")
    villager = end["role"] == "villager"
    if (player["ref"] == culprit) == villager:
        raise ValueError("Mismatched observer allegiance")
    reward = 1. if villager == (end["result"] == "village") else -1.
    turns = player["advice"]
    if len(turns) > 64:
        raise ValueError("Too many social actions")
    points = []
    last = 0
    for d in turns:
        key, revision, labels = d["key"], d["revision"], tuple(d["labels"])
        action = d["action"] if d["action"] is not None else d["default"]
        if (not allowed(key, labels) or d["default"] not in labels or action not in labels
                or type(revision) is not int or revision <= last):
            raise ValueError("Invalid or reordered social decision")
        last = revision
        credit = 0.
        if key.startswith("vote_"):
            vote = next((a for a in player["actions"] if a["revision"] == revision and a["goal"] == "vote"
                         and a["ok"]), None)
            if vote and villager and vote["target"]:
                credit = .25 if vote["target"] == culprit else -.25
        else:
            send = next((s for s in player["speech"] if s["revision"] == revision), None)
            if send is None or send["choice"] != action:
                raise ValueError("Proposal differs from the recorded speech action")
            if action != "silence" and send["status"] != "succeeded":
                credit = -.05
        points.append((key, labels, action, 1, credit))
    return [Experience(*p, next_key=points[i+1][0], next_legal=points[i+1][1])
            if i + 1 < len(points) else Experience(*p, status="terminated", outcome=reward)
            for i, p in enumerate(points)]


class Returns:
    """Mask extrapolation using distinct training games, not seats or Bellman passes."""
    def __init__(self):
        self.model = Values(CREDIT, min_support=2)
        self.rooms = Counter()

    def fit(self, games):
        samples, self.rooms = [], Counter()
        for trajectories in games:
            room = [d for rows in trajectories for d in rows]
            self.rooms.update({(s.key, s.action) for s in room})
            samples.extend(room)
        # Exclude a one-room pair from bootstrapping, even when the same
        # action was sampled by several players in that game.
        supported = [s for s in samples if self.rooms[s.key, s.action] >= 2]
        self.model = Values(CREDIT, min_support=2).fit(supported, passes=10)
        return self

    def choose(self, key, labels):
        scores = self.model.scores(key, labels)
        if len(scores) >= 2 and max(scores.values()) - min(scores.values()) > 1e-9:
            return max(scores, key=scores.get)

    def export(self):
        return {"spec": SPEC, "model": self.model.export(),
                "support": [[k, a, n] for (k, a), n in sorted(self.rooms.items())]}

    @classmethod
    def restore(cls, data):
        if type(data) is not dict or set(data) != {"spec", "model", "support"} or data["spec"] != SPEC:
            raise ValueError("Invalid social model")
        obj = cls()
        obj.model = Values.restore(data["model"])
        if obj.model.credit != CREDIT or obj.model.min_support != 2:
            raise ValueError("Wrong credit or support model")
        for key, label, n in data["support"]:
            if (key not in SITUATIONS or label not in SITUATIONS[key].actions or (key, label) in obj.rooms
                    or type(n) is not int or not 1 <= n <= 10000):
                raise ValueError("Invalid or duplicate room support")
            obj.rooms[key, label] = n
        if any(not 2 <= obj.rooms[k, a] <= n for k, a, n, _ in data["model"]["rows"]):
            raise ValueError("Unsupported estimated value")
        return obj


def policy(mode, *, stream=0, teachers=None, model=None):
    """Create a fresh seat controller. Inputs already exclude individual trajectories."""
    teachers = teachers or {}
    if mode in Q_MODES and model is None:
        raise ValueError("Learned selection needs a fitted model")
    if mode in ("ensemble", "hybrid") and not teachers:
        raise ValueError("Imitation needs at least one teacher")
    if mode not in MODES and mode not in teachers:
        raise ValueError("No recorded strategy with this name")
    votes = teach(teachers)
    rng = random.Random(stream)
    sources = Counter()

    def decide(key, labels):
        if (mode == "q_speech" and key.startswith("vote_")
                or mode == "q_ballot" and not key.startswith("vote_")):
            # Keep the action chosen by the ordinary controller. Deliberate
            # silence and explicit abstention are different from no advice.
            sources["outside_scope"] += 1
            return None
        if mode == "random" or mode == "explore" and rng.random() < .8:
            sources["random"] += 1
            return rng.choice(labels)
        if mode in Q_MODES:
            action = model.choose(key, labels)
            if action is not None:
                sources["q"] += 1
                return action
        if mode in ("ensemble", "hybrid"):
            sources["ensemble"] += 1
            return votes.choose(key, labels)
        if mode in teachers:
            sources["language"] += 1
            return teachers[mode][key]
        sources["rules"] += 1
        return None

    return Counsel(decide), sources
