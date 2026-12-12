"""Fit and score post-match witness models, using only evidence preceding a vote."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from statistics import fmean

from actor_autonomy import conditional
from actor_vigil import claims
from . import perspectives, stats


@dataclass(frozen=True)
class Ballot:
    # Indices are local to the example. Never use them as predictors.
    observation: conditional.Observation
    neutral: conditional.Rows
    evidence: tuple[float, ...]
    recent: tuple[float, ...]
    confirmed: int | None


@dataclass(frozen=True)
class Room:
    confirmed: int
    ballots: tuple[Ballot, ...]


def sample(player, roster, vote, culprit):
    listener = player["ref"]
    seen = [e for e in player["events"] if e["revision"] <= vote["revision"]]
    table = claims.project(listener, roster, vote["day"], seen)
    if table is None:
        return None
    neutral = claims.project(listener, roster, vote["day"], seen, neutral=True)
    refs = table.candidates

    def prior(memory):
        replay = perspectives.inference(listener, roster, seen, memory)
        return tuple(replay.risk[k] for k in refs)

    # The label and the actual vote are attached only after projection.
    return Ballot(conditional.Observation(table.rows, refs.index(culprit)), neutral.rows,
                  prior("evidence"), prior("recent"), refs.index(vote["target"]) if vote["target"] else None)


def collect(people, memory):
    audit = perspectives.evaluate(people, memory)
    if audit["incomplete_ledgers"] or len(people) != 4:
        raise ValueError("Expected four complete personal histories")
    roster = {p["ref"] for p in people}
    culprit = next(p["ref"] for p in people if p["summary"]["role"] != "villager")
    ballots, n = [], 0
    for p in people:
        if p["ref"] == culprit:
            continue
        for vote in p["actions"]:
            if vote["goal"] == "vote" and vote["ok"]:
                n += 1
                row = sample(p, roster, vote, culprit)
                if row:
                    ballots.append(row)
    if n != audit["ballots"]:
        raise ValueError("Ballot counts disagree")
    return Room(n, tuple(ballots))


def histogram(rooms):
    rows = conditional.pool(b.observation for room in rooms for b in room.ballots)
    return dict(rooms=len(rooms), ballots=sum(r.confirmed for r in rooms),
                patterns=[dict(options=["".join(map(str, row)) for row in item.rows],
                               label=item.label, count=item.count) for item in rows])


def decode(data):
    if type(data) is not dict or set(data) != {"rooms", "ballots", "patterns"}:
        raise ValueError("Unexpected training fields")
    patterns = data["patterns"]
    if type(patterns) is not list or not 1 <= len(patterns) <= 8192:
        raise ValueError("Expected supported patterns")
    result = []
    for pattern in patterns:
        if type(pattern) is not dict or set(pattern) != {"options", "label", "count"}:
            raise ValueError("Unexpected observation fields")
        options = pattern["options"]
        if (type(options) is not list or len(options) != 3 or any(type(s) is not str or len(s) != len(claims.COLUMNS)
                                    or set(s) - {"0", "1"} for s in options)):
            raise ValueError("Unexpected anonymous features")
        result.append(conditional.Observation(tuple(tuple(map(int, row)) for row in options),
                                              pattern["label"], pattern["count"]))
    if (tuple(result) != conditional.pool(result) or type(data["ballots"]) is not int
            or type(data["rooms"]) is not int or data["rooms"] < 1
            or not sum(r.count for r in result) <= data["ballots"] <= 1_000_000):
        raise ValueError("Unexpected observations or sample counts")
    return result


def fit(plan, data):
    observations = decode(data)
    if plan["features"] != {k: list(v) for k, v in claims.FEATURES.items()}:
        raise ValueError("Unexpected claim feature groups")
    models = {}
    for name, groups in plan["models"].items():
        columns = sum((claims.FEATURES[key] for key in groups), ())
        examples = (conditional.Observation(claims.subset(x.rows, columns), x.label, x.count)
                    for x in observations)
        models[name] = conditional.fit(columns, examples, l2=plan["l2"], iterations=plan["iterations"])
    return models


def support(items):
    """Count exposures by candidate, including whether the feature distinguishes any option."""
    totals = Counter()
    for item in items:
        totals["symmetric"] += item.count * (len(set(item.rows)) == 1)
        for i, name in enumerate(claims.COLUMNS):
            present = sum(row[i] for row in item.rows)
            totals[name + "_positive"] += item.count * present
            totals[name + "_true"] += item.count * item.rows[item.label][i]
            totals[name + "_informative"] += item.count * (0 < present < len(item.rows))
    return totals


def predictions(ballot, models):
    yield "uniform", (1/3, 1/3, 1/3)
    yield "evidence", ballot.evidence
    yield "recent", ballot.recent
    for name, model in models.items():
        def infer(rows):
            return model.probabilities(claims.subset(rows, model.columns))
        yield name, infer(ballot.observation.rows)
        if name in ("story", "full"):
            yield name + "_neutral", infer(ballot.neutral)


def score(rooms, models, threshold):
    """Aggregate within a start. One vote can be a missing observation for all models."""
    n = sum(room.confirmed for room in rooms)
    counts, actual = {}, Counter()
    ballots = [b for room in rooms for b in room.ballots]
    for b in ballots:
        label = b.observation.label
        def result(choice):
            return "abstained" if choice is None else "correct" if choice == label else "mistaken"
        actual[result(b.confirmed)] += 1
        for name, probs in predictions(b, models):
            predicted = claims.decide((1, 2, 3), probs, threshold)
            count = counts.setdefault(name, Counter())
            count["brier"] += sum((value - (j == label)) ** 2 for j, value in enumerate(probs))
            count[result(predicted-1 if predicted else None)] += 1
    return dict(rooms=len(rooms), ballots=n, included=len(ballots), excluded=n-len(ballots),
                actual=actual, models=counts, support=support(b.observation for b in ballots))


def summarize(blocks):
    """Weight eligible votes equally within starts, then give each observed start equal weight."""
    active = {k: b for k, b in blocks.items() if b["included"]}
    counts = {k: sum(b[k] for b in blocks.values()) for k in ("rooms", "ballots", "included", "excluded")}
    actual = {k: sum(b["actual"].get(k, 0) for b in active.values()) for k in ("correct", "mistaken", "abstained")}
    overall, paired = {}, {}
    def values(model, key):
        return {k: b["models"][model].get(key, 0) / b["included"] for k, b in active.items()}
    if active:
        for name in next(iter(active.values()))["models"]:
            overall[name] = {"brier": fmean(values(name, "brier").values())}
            for key in actual:
                overall[name][key] = sum(b["models"][name].get(key, 0) for b in active.values())
        for first, second in (("attributed", "evidence"), ("story", "attributed"), ("attributed", "support"),
                              ("order", "attributed"), ("full", "story"), ("story_neutral", "story"),
                              ("full_neutral", "full"), ("attributed", "recent")):
            paired[first + "_minus_" + second] = {
                key: stats.paired(values(first, key), values(second, key)) for key in ("brier", "mistaken", "correct")}
    features = Counter()
    for block in active.values():
        features.update(block["support"])
    return dict(**counts, observed=len(active), missing=len(blocks)-len(active), actual=actual, support=features,
                models=overall, paired=paired)
