"""Empirical errors that no deterministic rule on a given transcript can avoid.

The observer and peer prefixes exist only in the local evaluator. The public
output contains counts over a whole game comparison, never participant IDs.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import permutations, takewhile

from actor_vigil.events import VOICES
from . import horizons, intentions, stats


DESIGNS = {
    "agents": {"strategies": (("rules", "q"), ("ensemble", "hybrid"))},
    "transfer": {"ballot": (("rules", "ballot"), ("speech", "both")),
                 "speech": (("rules", "speech"), ("ballot", "both"))},
}
LEVELS = ("estimate", "common", "owner", "peer")
SIDES = ("civilian", "marked")
CHANGES = ("same", "to_abstention", "from_abstention", "other_name")
FIELDS = ("phase", "voice", "source", "target", "intent", "subject")
# Cells are disjoint. Each comparison belongs only to its deepest matching level.
KEYS = {f"{side}.{level}.{change}" for side in SIDES for level in ("different", *LEVELS) for change in CHANGES}


@dataclass
class Account:
    seats: tuple
    votes: dict
    estimates: dict
    messages: dict


def project(events, peer=None):
    return tuple(tuple(e[k] for k in FIELDS) for e in events
                 if horizons.early(e) and (peer is None or e["voice"] == "council" or
                                           e["voice"] in VOICES and peer in (e["source"], e["target"])))


def capture(players, memory):
    predictions, _, votes = intentions.reconstruct(players, memory)
    seats = tuple((p["ref"], p["summary"]["role"]) for p in players)
    messages = {p["ref"]: p["events"] for p in players}
    return Account(seats, votes, predictions, messages)


def inputs(account, owner, peer):
    guess = account.estimates[owner][peer]
    # The first three levels are accessible to the observer. Only the
    # postgame diagnostic at the final level includes another person's data.
    yield guess.shared, guess.claim
    yield project(account.messages[owner], peer)
    yield project(account.messages[owner])
    yield project(account.messages[peer])


def compare(left, right):
    if left.seats != right.seats:
        raise ValueError("Different ordered roster or roles")
    roles = dict(left.seats)
    counts = Counter()
    for owner, peer in permutations(left.votes.keys() & right.votes.keys(), 2):
        values = zip(inputs(left, owner, peer), inputs(right, owner, peer), strict=True)
        depth = sum(1 for _ in takewhile(lambda t: t[0] == t[1], values))
        level = LEVELS[depth - 1] if depth else "different"
        a, b = left.votes[peer], right.votes[peer]
        change = ("same" if a == b else "to_abstention" if b == 0 else
                  "from_abstention" if a == 0 else "other_name")
        side = "civilian" if roles[peer] == "villager" else "marked"
        counts[f"{side}.{level}.{change}"] += 1
    return dict(counts)


def extract(panel, plan, data):
    return {a + "-" + b: {str(s): compare(data[a][s], data[b][s]) for s in plan.seeds}
            for group in DESIGNS[panel].values() for a, b in group}


def validate(raw):
    if (not isinstance(raw, dict) or not raw.keys() <= KEYS or
            any(type(n) is not int or not 1 <= n <= 12 for n in raw.values())):
        raise ValueError("Unrecognized comparison data")
    # Every jointly eligible speaker has the same number of observers.
    others = {0: 0, 2: 1, 6: 2, 12: 3}.get(sum(raw.values()))
    outcomes = Counter()
    for key, n in raw.items():
        side, _, change = key.split(".")
        outcomes[side, change] += n
    marked = sum(outcomes["marked", k] for k in CHANGES)
    if (others is None or marked not in (0, others) or others == 3 and marked != 3
            or any(n % max(1, others) for n in outcomes.values())):
        raise ValueError("Impossible set of matched ballots")
    return Counter(raw)


def summarize(rows, opportunities, sides=SIDES):
    merged = sum(rows.values(), Counter())
    eligible = sum(n for key, n in merged.items() if key.split(".")[0] in sides)
    levels = {}
    for i, name in enumerate(LEVELS):
        outcomes = Counter()
        starts = set()
        for seed, row in rows.items():
            for key, count in row.items():
                side, depth, change = key.split(".")
                if side in sides and depth in LEVELS[i:]:
                    outcomes[change] += count
                    if change != "same":
                        starts.add(seed)
        matched = outcomes.total()
        different = matched - outcomes["same"]
        levels[name] = dict(matched=matched, different=different, starts=len(starts),
                            unavoidable_fraction=different / (2 * opportunities),
                            **{k: outcomes[k] for k in CHANGES if k != "same"})
    return dict(possible=opportunities, eligible=eligible, missing=opportunities-eligible, levels=levels)


def aggregate(panel, plan, blocks):
    design = DESIGNS[panel]
    pairs = [a + "-" + b for group in design.values() for a, b in group]
    if (plan.seats != 4 or set(blocks) != set(pairs)
            or any(set(rows) != {str(s) for s in plan.seeds} for rows in blocks.values())):
        raise ValueError("Expected all registered comparisons")
    reports = {}
    for label, group in design.items():
        # Add only disjoint arm pairs. Never add the two transfer directions.
        if len({x for pair in group for x in pair}) != 2 * len(group):
            raise ValueError("Repeated arm in a comparison")
        rows = {s: sum((validate(blocks[a + "-" + b][str(s)]) for a, b in group), Counter())
                for s in plan.seeds}
        n = len(group) * len(plan.seeds)
        reports[label] = dict(all=summarize(rows, 12*n),
                              civilian=summarize(rows, 9*n, ("civilian",)),
                              marked=summarize(rows, 3*n, ("marked",)))
    return stats.rounded(reports)
