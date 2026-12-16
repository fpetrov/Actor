"""Aggregate owner-only strategic experience from authoritative Vigil episodes."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import math
import random
import time

from .handbook import handbook

from actor_autonomy.director import Decision
from actor_autonomy.learning import Credit, Demonstration, Experience, Imitation, Values

SPEC = "vigil.options.v1"
TEAMS = {"villager": "village", "werewolf": "monster", "vampire": "monster"}


def state_key(frame):
    """No positions, text, person/seat identifiers or another player's assignment."""
    x = frame.facts
    need = "order" if x["need_field"] else "done" if x["works"] >= handbook().watchWorkGoal else "work"
    health = "hurt" if x["bleeding"] else "help" if x["patient"] else "ready"
    risk = "danger" if x["danger"] else "warning" if x.get("heard_danger") else "quiet"
    return ":".join((SPEC, TEAMS[x["role"]], x["phase"], need, health, risk,
                     str(int(bool(x["item.bandage"]))), str(int(x["coins"] >= 3)),
                     str(int(x["runes"] >= 3)), str(int(x["night_form"])),
                     str(int(bool(x.get("heard_request"))))))


def progress(d: Decision):
    """Shaping from completed effects only. Avoid awarding unrelated team progress."""
    if d.result.status != "succeeded" or d.result.confirmed < 1:
        return 0.
    a, b = d.before.facts, d.after.facts
    if d.choice == "order" and b["orders"] > a["orders"]:
        return .65
    if d.choice in ("craft", "finish", "earn") and b["coins"] > a["coins"]:
        return .3
    if d.choice == "attune":
        return .2 * max(0, b["runes"] - a["runes"])
    if d.choice in ("rescue", "recover") and b["item.bandage"] < a["item.bandage"]:
        return .85
    if d.choice == "provision" and b["item.bandage"] > a["item.bandage"]:
        return .15
    return 0.


@dataclass(frozen=True)
class _Point:
    started: float
    key: str
    mask: tuple[str, ...]
    action: str
    reward: float
    source: str


class Tape:
    """One private owner. No cross-owner replay until after final grading."""
    def __init__(self, frame, *, clock=time.monotonic):
        self.boundary = frame.boundary[:2]
        self.team = TEAMS[frame.facts["role"]]
        self.clock = clock
        self.sequence = frame.sequence
        self.points = []
        self.effects = Counter()
        self._closed = False

    def _check(self, frame):
        if (self._closed or frame.boundary[:2] != self.boundary or frame.sequence < self.sequence
                or TEAMS.get(frame.facts["role"]) != self.team):
            raise ValueError("An episode cannot change owner, round, allegiance or run backwards")

    def __call__(self, d: Decision):
        self._check(d.before)
        self._check(d.after)
        if (d.after.sequence < d.before.sequence or d.choice not in d.candidates
                or d.before.status != "playing" or len(self.points) >= 4096):
            raise ValueError("Invalid recorded decision")
        self.sequence = d.after.sequence
        start = self.clock() - d.result.elapsed
        if d.after.boundary[:2] != d.before.boundary[:2]:
            raise ValueError("Actor changed during action")
        self.points.append(_Point(start, state_key(d.before), d.candidates, d.choice, progress(d), d.source))
        if d.result.status == "succeeded" and d.result.confirmed:
            self.effects[d.choice] += 1

    def close(self, final):
        self._check(final)
        self._closed = True
        now = self.clock()
        rows = []
        labels = []
        for i, point in enumerate(self.points):
            nxt = self.points[i + 1] if i + 1 < len(self.points) else None
            # 10 ticks per wall second. Charge elapsed time up to the next
            # actual decision, including the interval before terminal feedback.
            ticks = max(1, math.ceil(((nxt.started if nxt else now) - point.started) * 10))
            fields = (point.key, point.mask, point.action, ticks, point.reward)
            if nxt:
                sample = Experience(*fields, next_key=nxt.key, next_legal=nxt.mask)
            elif final.status == "terminated" and final.outcome in {"village", "monster"}:
                sample = Experience(*fields, status="terminated", outcome=1. if self.team == final.outcome else -1.)
            else:
                sample = Experience(*fields, status="truncated")
            rows.append(sample)
            labels.append(Demonstration(point.key, point.mask, point.action, point.source))
        return rows, labels


def records(rows, labels):
    """Trusted evaluator format for private local storage only."""
    return {"spec": SPEC, "transitions": [asdict(r) for r in rows], "decisions": [asdict(d) for d in labels]}


def restore(data):
    if (type(data) is not dict or set(data) != {"spec", "transitions", "decisions"}
            or data["spec"] != SPEC or len(data["transitions"]) > 4096
            or len(data["transitions"]) != len(data["decisions"])):
        raise ValueError("Invalid trajectory file")
    rows, labels = [], []
    for raw, decision in zip(data["transitions"], data["decisions"]):
        s = Experience(**{**raw, "legal": tuple(raw["legal"]), "next_legal": tuple(raw["next_legal"])})
        d = Demonstration(**{**decision, "legal": tuple(decision["legal"])})
        if ((s.key, s.action, s.legal) != (d.key, d.action, d.legal) or not s.key.startswith(SPEC + ":")
                or rows and (rows[-1].next_key, rows[-1].next_legal) != (s.key, s.legal)):
            raise ValueError("Broken trajectory link")
        rows.append(s)
        labels.append(d)
    if rows and rows[-1].status == "continue":
        raise ValueError("Missing episode boundary")
    return rows, labels


class Tactics:
    """Each arm keeps objective returns distinct from supervised decisions."""
    def __init__(self, *, support=2):
        self.values = Values(Credit(gamma=.9995, tick_cost=.0002, outcome_weight=2.), min_support=support)
        self.clone = Imitation()

    def fit(self, episodes):
        data, self.clone = [], Imitation()
        for trajectory, labels in episodes:
            data.extend(trajectory)
            for d in labels:
                if len(d.legal) > 1:
                    self.clone.teach(d)
        self.values.fit(data, passes=12)
        return self

    def online(self, trajectory):
        for sample in reversed(trajectory):
            self.values.update(sample)

    def selector(self, mode, *, seed=0, epsilon=0.):
        if mode not in {"rules", "clone", "q", "hybrid"} or not 0 <= epsilon <= 1:
            raise ValueError("Unsupported tactical policy")
        rng = random.Random(seed)

        def choose(frame, legal):
            if epsilon and rng.random() < epsilon:
                return rng.choice(legal)
            key = state_key(frame)
            if mode in ("q", "hybrid"):
                scores = self.values.scores(key, legal)
                if len(scores) >= 2:
                    return max(scores, key=scores.get)
            if mode in ("clone", "hybrid"):
                return self.clone.choose(key, legal)
            return None

        return choose

    def export(self):
        return {"spec": SPEC, "q": self.values.export(), "clone": self.clone.export()}

    @classmethod
    def load(cls, data):
        if type(data) is not dict or set(data) != {"spec", "q", "clone"} or data["spec"] != SPEC:
            raise ValueError("Incompatible Vigil policy")
        result = cls()
        result.values, result.clone = Values.restore(data["q"]), Imitation.restore(data["clone"])
        return result
