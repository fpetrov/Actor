"""Test what a public claim predicts about its author's ballot, including false claims."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import permutations

from actor_vigil import expectation
from actor_vigil.dialogue import Statement
from actor_vigil.events import VOICES
from actor_vigil.social_memory import Receipt
from . import horizons, perspectives

METHODS = ("shared", "declared", "broad", "claim", "concern")
GROUPS = ("all", "civilian", "marked", "truthful", "false")
METRICS = ("hit", "named", "wrong_name", "missed_name", "changed", "fixed", "lost")
COLUMNS = {"pairs", "voted", *(f"{m}_{k}" for m in METHODS for k in METRICS)}


def choices(observer, roster, events, memory):
    """No role, ballot or peer history is available on this side of the comparison."""
    heard = [Receipt(e["number"], 1, 0., e["voice"], e["source"], e["target"],
                     Statement(e["intent"], e["subject"])) for e in events
             if horizons.early(e) and e["voice"] in VOICES | {"council"}]
    out = {}
    for peer in roster:
        if peer == observer:
            continue
        common = [r for r in heard if r.mode == "council" or peer in (r.target, r.speaker)]
        out[peer] = expectation.estimate(roster, peer, common, memory, 1)
    return out


def score(guess: expectation.Intention, ballot: int):
    totals = Counter(pairs=1, voted=int(bool(ballot)))
    base = guess.shared == ballot
    for method in METHODS:
        value = getattr(guess, method)
        correct = value == ballot
        diffs = dict(hit=correct, named=correct and bool(value), wrong_name=bool(value) and not correct,
                     missed_name=bool(ballot) and not value, changed=value != guess.shared,
                     fixed=correct and not base, lost=base and not correct)
        totals.update({f"{method}_{k}": 1 for k, yes in diffs.items() if yes})
    return totals


def reconstruct(players, memory):
    """Forecast first, then join verified first-day ballots for offline grading."""
    roster = tuple(sorted(p["ref"] for p in players))
    if len(set(roster)) != len(roster) or len(roster) != 4:
        raise ValueError("Expected four distinct players")
    predictions = {p["ref"]: choices(p["ref"], roster, p["events"], memory) for p in players}
    culprit, = [p["ref"] for p in players if p["summary"]["role"] != "villager"]
    votes = {}
    for p in players:
        me, events = p["ref"], p["events"]
        perspectives.verify_replay(p, roster, memory)
        if p["evicted"]:
            raise ValueError("Incomplete history")
        actions = [a for a in p["actions"] if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
        if actions:
            action, = actions
            if (action["phase"] != "voting" or action["target"] not in (0, *roster) or action["target"] == me
                    or any(horizons.early(e) and e["revision"] > action["revision"] for e in events)):
                raise ValueError("Invalid vote history")
            votes[me] = action["target"]
    return predictions, culprit, votes


def evaluate(players, memory):
    predictions, culprit, votes = reconstruct(players, memory)
    result = defaultdict(Counter)
    result["all"]["pairs"] = 0
    for me, peer in permutations(votes, 2):
        guess = predictions[me][peer]
        counts = score(guess, votes[peer])
        result["all"].update(counts)
        result["civilian" if peer != culprit else "marked"].update(counts)
        if guess.claim:
            result["truthful" if guess.claim == culprit else "false"].update(counts)
    return {k: dict(row) for k, row in result.items()}


def validate(raw):
    if "all" not in raw or not raw.keys() <= set(GROUPS):
        raise ValueError("Unexpected vote sample")
    groups = {k: Counter(raw.get(k, {})) for k in GROUPS}
    total = groups["all"]
    for key, c in groups.items():
        if (not c.keys() <= COLUMNS or any(type(n) is not int or not 0 <= n <= 12 for n in c.values())
                or c["voted"] > c["pairs"]):
            raise ValueError("Inconsistent vote sample")
        for m in METHODS:
            hits, named, wrong, missed, changed, fixed, lost = (c[f"{m}_{k}"] for k in METRICS)
            if (hits + wrong + missed != c["pairs"] or named > hits or named + missed > c["voted"]
                    or hits - named > c["pairs"] - c["voted"] or fixed + lost > changed or changed > c["pairs"]
                    or hits - c["shared_hit"] != fixed - lost or m == "shared" and changed
                    or fixed > hits or lost > c["shared_hit"]):
                raise ValueError("Inconsistent forecast counts")
        if key in ("truthful", "false") and any(c["declared_" + k] != c["claim_" + k] for k in METRICS):
            raise ValueError("Inconsistent declaration")
    count = {0: 0, 2: 1, 6: 2, 12: 3}.get(total["pairs"])
    if (count is None or groups["marked"]["pairs"] not in (0, count)
            or count == 3 and groups["marked"]["pairs"] != 3
            or total["voted"] % max(1, count)
            or groups["truthful"]["pairs"] + groups["false"]["pairs"] !=
            total["claim_named"] + total["claim_wrong_name"]):
        raise ValueError("Incomplete set of voter pairs")
    for k in COLUMNS:
        if (groups["civilian"][k] + groups["marked"][k] != total[k]
                or groups["truthful"][k] + groups["false"][k] > total[k]):
            raise ValueError("Incomplete role or claim groups")
    return groups


def aggregate(plan, blocks):
    from . import matched, stats

    if (plan.seats != 4 or set(blocks) != set(plan.arms)
            or any(set(rows) != {str(s) for s in plan.seeds} for rows in blocks.values())):
        raise ValueError("Require a complete four-player panel")
    totals, arms, gaps = defaultdict(Counter), defaultdict(Counter), Counter()
    for arm, rows in blocks.items():
        for seed, raw in rows.items():
            groups = validate(raw)
            for k, c in groups.items():
                totals[k].update(c)
            c = groups["all"]
            arms[arm].update(c)
            gaps[seed] += c["declared_hit"] - c["shared_hit"]
    unit = len(plan.arms) * 12
    primary = matched.contrast([gaps[str(s)] for s in plan.seeds], unit=unit)
    primary["no_extra_wrong_names"] = totals["all"]["declared_wrong_name"] <= totals["all"]["shared_wrong_name"]
    result = dict(possible=len(plan.seeds)*unit, primary=primary, groups=totals, arms=arms)
    if set(plan.arms) == {"rules", "speech", "ballot", "both"}:
        result["transfer"] = transfer(plan, blocks)
    return stats.rounded(result)


def transfer(plan, blocks):
    """Compare the change in forecast accuracy across speech and ballot interventions."""
    from . import matched

    order = ("rules", "speech", "ballot", "both")
    if any(plan.arms[k].guide != (k if k == "rules" else "transfer_" + k) for k in order):
        raise ValueError("Different learned voting conditions")
    increments, false = {}, defaultdict(Counter)
    for k in order:
        for seed in plan.seeds:
            c = validate(blocks[k][str(seed)])
            increments[k, seed] = c["all"]["declared_hit"] - c["all"]["shared_hit"]
            false[k].update(c["false"])
    speech, ballot, interaction = [], [], []
    for seed in plan.seeds:
        base, words, vote, joint = (increments[k, seed] for k in order)
        speech.append(words + joint - base - vote)
        ballot.append(vote + joint - base - words)
        interaction.append(joint - words - vote + base)
    return dict(contrasts=matched.family(dict(speech=(speech, 24), ballot=(ballot, 24),
                                            interaction=(interaction, 12))), false=false)
