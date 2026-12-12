"""Induce small, guarded programs from successes, then retest them on fresh episodes.

A library contains a public operation vocabulary and aggregate validation.
Observations, player IDs, dialogue, arbitrary arguments and failed trajectories
stay in memory in the owner process. Only a trusted application sets the vocabulary.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3

from .jobs import JobQueue, meets
from .port import Effect, Environment, Frame, Operation, identifier
from .recipes import Call, Check, Checks, Invoke, Recipe, Strict


def signature(action: Invoke):
    return json.dumps(action.model_dump(mode="json"), sort_keys=True, allow_nan=False).encode()


@dataclass(frozen=True)
class Move:
    start: Frame
    operation: Operation
    effect: Effect
    end: Frame


class Recorder:
    """One demonstration or test. Discard after extracting aggregate data."""
    def __init__(self, env: Environment):
        self.env = env
        self.moves: list[Move] = []

    def read(self):
        return self.env.read()

    def validate(self, operation):
        self.env.validate(operation)

    async def wait_newer(self, after):
        return await self.env.wait_newer(after)

    async def dispatch(self, operation, expected, progress):
        if len(self.moves) >= 64:
            raise ValueError("Trace budget exceeded")
        result = await self.env.dispatch(operation, expected, progress)
        self.moves.append(Move(expected, operation, result, self.read()))
        return result


class Vocabulary(Strict):
    """One versioned public task. Only equality predicates can form learned branches."""
    game: str
    name: str
    actions: tuple[Invoke, ...]
    prerequisite: Checks
    goal: Checks
    stages: tuple[Check, ...] = ()
    features: tuple[Check, ...] = ()

    def model_post_init(self, __context):
        identifier(self.game)
        identifier(self.name)
        if not self.goal or not 1 <= len(self.actions) <= 128 or len(self.stages) + len(self.features) > 64:
            raise ValueError("Provide bounded public actions and a goal")
        if len({signature(a) for a in self.actions}) != len(self.actions):
            raise ValueError("Duplicate public action")
        if (any(c.test != "eq" for c in (*self.stages, *self.features))
                or len({s.fact for s in self.stages}) > 1):
            raise ValueError("Use a single public stage and equality branches")

    @property
    def digest(self):
        return sha256(self.model_dump_json().encode()).hexdigest()

    def validate(self, recipe):
        # Compare canonical JSON. Python alone considers True equal to 1.
        body = Recipe.decode(recipe.encode())
        actions = {signature(a) for a in self.actions}
        stages = {c.model_dump_json() for c in self.stages}
        features = {c.model_dump_json() for c in self.features}
        clean = []
        for step in body.steps:
            if not isinstance(step, Call) or signature(step.action) not in actions:
                raise ValueError("Operation is outside the public vocabulary")
            if step.when and (len(step.when) != 2 or step.when[0].model_dump_json() not in stages
                              or step.when[1].model_dump_json() not in features):
                raise ValueError("Unregistered condition")
            if step.expect and (len(step.expect) != 1 or step.expect[0].model_dump_json() not in stages):
                raise ValueError("Unregistered effect")
            clean.append(_call(step.action, step.when, step.expect))
        if self.recipe(tuple(clean)).encode() != body.encode():
            raise ValueError("Unsupported instruction or modified public contract")
        return body

    def recipe(self, steps):
        return Recipe(name=self.name, prerequisite=self.prerequisite, goal=self.goal, steps=steps)


def _call(action, when=(), expect=()):
    return Call(action=action, when=when, expect=expect, timeout=60., stall=12.)


@dataclass(frozen=True)
class Candidate:
    """Do not serialize training block identifiers to the shared store."""
    vocabulary: str
    body: bytes
    blocks: frozenset[str]

    def recipe(self, spec: Vocabulary):
        if self.vocabulary != spec.digest:
            raise ValueError("The capability profile changed")
        return spec.validate(Recipe.decode(self.body))


def _example(spec, moves, actions):
    if not 1 <= len(moves) <= 32:
        return None
    start, end = moves[0].start, moves[-1].end
    if (not meets(start, spec.prerequisite) or meets(start, spec.goal)
            or not meets(end, spec.goal) or end.status == "truncated"):
        return None
    sequence, row = start.sequence, []
    for m in moves:
        action = signature(Invoke(name=m.operation.name, arguments=dict(m.operation.arguments)))
        if (m.start.boundary != start.boundary or m.end.boundary != start.boundary
                or m.start.status != "playing" or m.end.status == "truncated"
                or action not in actions or m.operation.name not in m.start.legal
                or not m.effect.confirmed or not sequence <= m.start.sequence < m.effect.sequence <= m.end.sequence):
            return None
        sequence = m.end.sequence
        row.append((action, m.start, m.end))
    return row


def _fit_column(spec, column, actions):
    """One categorical split when it improves majority agreement.

    A successful branch changes the stage, so the next guard cannot run
    the alternate route as well. Unrepresented stages do not get a split.
    """
    counts = Counter(a for a, _, _ in column)
    chosen, score = counts.most_common(1)[0]
    result = [_call(actions[chosen])]
    if len(counts) == 1:
        return result
    current = next((c for c in spec.stages if all(c.holds(x) for _, x, _ in column)), None)
    after = next((c for c in spec.stages if all(c.holds(y) for _, _, y in column)), None)
    if current is None or after is None or any(current.holds(y) for _, _, y in column):
        return result
    by_feature = defaultdict(list)
    for c in spec.features:
        by_feature[c.fact].append(c)
    for options in by_feature.values():
        groups = [[a for a, x, _ in column if c.holds(x)] for c in options]
        if any(len(g) < 2 for g in groups) or any(
                sum(c.holds(x) for c in options) != 1 for _, x, _ in column):
            continue
        major = [Counter(g).most_common(1)[0] for g in groups]
        agreement = sum(n for _, n in major)
        if agreement > score:
            score = agreement
            result = [_call(actions[a], (current, test), (after,)) for test, (a, _) in zip(options, major)]
    return result


def induce(spec: Vocabulary, examples: Iterable[tuple[str, list[Move]]]) -> Candidate:
    """Align successes by the most common length. Use one demonstration per block."""
    actions = {signature(a): a for a in spec.actions}
    lengths, blocks = defaultdict(list), set()
    for n, (block, moves) in enumerate(examples):
        if n >= 1024 or type(block) is not str or not block or block in blocks:
            raise ValueError("Provide at most 1024 distinct training blocks")
        blocks.add(block)
        row = _example(spec, moves, actions)
        if row:
            lengths[len(row)].append(row)
    best = max(lengths.values(), key=len, default=[])
    if len(best) < 3:
        raise ValueError("Insufficient repeatable successes")
    steps = tuple(step for col in zip(*best, strict=True) for step in _fit_column(spec, col, actions))
    return Candidate(spec.digest, spec.validate(spec.recipe(steps)).encode(), frozenset(blocks))


@dataclass(frozen=True)
class Trial:
    block: str
    version: str
    success: bool
    ticks: int


def version(spec, body):
    return sha256(spec.digest.encode() + body).hexdigest()


async def trial(spec: Vocabulary, candidate: Candidate, block: str, env: Environment):
    if type(block) is not str or not block or block in candidate.blocks:
        raise ValueError("Validation must use a fresh episode block")
    recipe = candidate.recipe(spec)
    before = env.read()
    if not meets(before, spec.prerequisite) or meets(before, spec.goal):
        raise ValueError("No applicable opportunity")
    recorder = Recorder(env)
    async with JobQueue(recorder) as queue:
        result = await queue.submit(recipe).wait()
    success = (result.reason == "goal_confirmed" and result.confirmed > 0
               and meets(env.read(), spec.goal))
    return Trial(block, version(spec, candidate.body), success,
                 sum(m.effect.duration_ticks for m in recorder.moves))


def lower_bound(successes, total):
    """Wilson 95% lower bound, descriptively ranking independent trial blocks."""
    z = 1.959963984540054
    p = successes / total
    return (p + z*z/(2*total) - z * math.sqrt(p*(1-p)/total + z*z/(4*total**2))) / (1 + z*z/total)


@dataclass(frozen=True)
class Entry:
    version: str
    recipe: Recipe
    attempts: int
    successes: int
    mean_ticks: float


class Library:
    """Versioned application-owned SQLite store. Explicit approval and retirement.

    The application supplies the vocabulary on every read. A successful
    promotion is immutable. Retiring a version prevents accidental revival.
    """
    def __init__(self, path: Path):
        self.path = Path(path)
        with closing(self._open()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS skill_v1 (
                digest TEXT PRIMARY KEY, vocabulary TEXT NOT NULL, body BLOB NOT NULL,
                attempts INTEGER NOT NULL, successes INTEGER NOT NULL,
                ticks INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1)""")

    def _open(self):
        db = sqlite3.connect(self.path, timeout=2.)
        db.execute("PRAGMA trusted_schema=OFF")
        return db

    def promote(self, spec: Vocabulary, candidate: Candidate, trials: list[Trial]):
        candidate.recipe(spec)
        digest = version(spec, candidate.body)
        n = len(trials)
        if (len(candidate.blocks) < 3 or not 12 <= n <= 1024 or len({t.block for t in trials}) != n
                or any(type(t.block) is not str or not t.block or t.block in candidate.blocks
                       or t.version != digest or type(t.success) is not bool or type(t.ticks) is not int
                       or not int(t.success) <= t.ticks <= 100_000_000 for t in trials)):
            raise ValueError("Expected independent validation blocks for this exact candidate")
        successes = sum(t.success for t in trials)
        ticks = sum(t.ticks for t in trials if t.success)
        if lower_bound(successes, n) < .65:
            raise ValueError("Candidate failed the validation threshold")
        with closing(self._open()) as db, db:
            result = db.execute("INSERT OR IGNORE INTO skill_v1 VALUES (?,?,?,?,?,?,1)",
                                (digest, spec.digest, candidate.body, n, successes, ticks))
            if not result.rowcount:
                raise ValueError("Version already evaluated")
        return digest

    def find(self, spec: Vocabulary, env: Environment) -> list[Entry]:
        current = env.read()
        if (current.status != "playing" or not meets(current, spec.prerequisite)
                or meets(current, spec.goal)):
            return []
        entries = []
        with closing(self._open()) as db:
            rows = db.execute("""SELECT digest, body, attempts, successes, ticks FROM skill_v1
                                WHERE vocabulary=? AND active=1 AND length(body)<=16384""", (spec.digest,))
            for digest, body, n, wins, ticks in rows:
                if (type(body) is not bytes or digest != version(spec, body)
                        or not all(type(v) is int for v in (n, wins, ticks)) or not 12 <= n <= 1024
                        or not 1 <= wins <= n or not wins <= ticks <= n*100_000_000
                        or lower_bound(wins, n) < .65):
                    continue
                try:
                    recipe = spec.validate(Recipe.decode(body)).checked(env)
                except (ValueError, TypeError, KeyError):
                    continue
                entries.append(Entry(digest, recipe, n, wins, ticks / wins))
        return sorted(entries, key=lambda e: (-lower_bound(e.successes, e.attempts), e.mean_ticks, e.version))

    def retire(self, digest: str):
        with closing(self._open()) as db, db:
            return bool(db.execute("UPDATE skill_v1 SET active=0 WHERE digest=? AND active=1",
                                   (digest,)).rowcount)
