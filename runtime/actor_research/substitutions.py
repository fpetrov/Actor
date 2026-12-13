"""Recount an observed council with frozen ballots from either or both sides.

The selector receives only one traveller's inputs. The postgame evaluator
checks decisions and official totals before publishing anonymous counts.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from actor_vigil import counsel
from . import horizons, matched, perspectives, stats, verdict

ARMS = ("formal", "plain_village", "plain_monster", "plain_both")
ORDERS = ("original", "civilians", "marked", "both")
LEADS = ("sole_marked", "shared_marked", "sole_innocent", "shared_innocent", "no_exile")
CIVILIAN = ("correct", "mistaken", "abstained")
HIDDEN = ("vampire", "werewolf")


@dataclass(frozen=True)
class Choice:
    original: int
    proposed: int


def propose(owner, role, roster, seats, events, memory, revision, model):
    """Two selectors at one decision, before the authority's tally is consulted."""
    if (role not in ("villager", *HIDDEN) or owner not in roster or not set(roster) <= set(seats)
            or len(seats) != len(set(seats)) or not all(type(s) is int and 1 <= s <= 64 for s in seats)
            or type(revision) is not int or revision <= 0):
        raise ValueError("Invalid voter, seating or decision time")
    if any(e["revision"] > revision or not (
            horizons.early(e) or e["day"] == 1 and e["phase"] == "voting") for e in events):
        raise ValueError("Non-causal history")
    book = perspectives.replay_ledger(owner, roster, events, memory, role=role, audit=True)
    others = {ref: pos for pos, ref in enumerate(seats, 1) if ref != owner}
    default = book.suspect()
    if book.cursed:
        default = next((r.subject for r in reversed(book.turns) if r.speaker == owner
                        and r.intent in ("report", "accuse") and r.day == book.day), 0)
    choice = default
    if not book.direct and not book.cleared:
        choice = counsel.Counsel(model.choose).vote(book, others, default, revision)
    return Choice(default if default in others else 0, choice if choice in others else 0)


def predict(player, roster, seats, memory, model):
    if player["evicted"]:
        raise ValueError("Incomplete first council history")
    actions = [a for a in player["actions"] if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
    if not actions:
        return None
    if len(actions) != 1 or actions[0]["phase"] != "voting":
        raise ValueError("Ambiguous decision time")
    revision = actions[0]["revision"]
    before = [e for e in player["events"] if e["revision"] <= revision]
    return propose(player["ref"], player["summary"]["role"], roster, seats, before, memory, revision, model)


def outcome(tally, marked):
    eligible = verdict.leaders(tally)
    if not eligible:
        return "no_exile"
    return ("sole_" if len(eligible) == 1 else "shared_") + ("marked" if marked in eligible else "innocent")


def recount(ballot, choices, marked):
    """Only subtract each known ballot once. Keep all other voters fixed."""
    index = {ref: i for i, ref in enumerate(ballot.seats, 1)}
    if len(choices) != 4 or marked not in choices or not choices.keys() <= index.keys():
        raise ValueError("Require the complete controlled group")
    index[0] = 0
    remaining = ballot.tally
    for ref, pair in choices.items():
        if any(type(v) is not int or v not in index or v == ref for v in (pair.original, pair.proposed)):
            raise ValueError("Ineligible ballot")
        remaining[index[pair.original]] -= 1
    if min(remaining) < 0:
        raise ValueError("Missing original ballots")
    row = {}
    for name in ORDERS:
        slips = {r: pair.proposed if name == "both" or name == ("marked" if r == marked else "civilians")
                 else pair.original for r, pair in choices.items()}
        totals = remaining.copy()
        for slip in slips.values():
            totals[index[slip]] += 1
        row[name] = outcome(totals, index[marked])
        if name in ("original", "both"):
            prefix = "base_" if name == "original" else "new_"
            blanks = sum(v == 0 for r, v in slips.items() if r != marked)
            correct = sum(v == marked for v in slips.values())
            row.update({prefix + "correct": correct, prefix + "abstained": blanks,
                        prefix + "mistaken": 3 - blanks - correct,
                        prefix + "marked_abstain": int(slips[marked] == 0)})
    row["changed_civilians"] = sum(c.original != c.proposed for r, c in choices.items() if r != marked)
    row["changed_marked"] = int(choices[marked].original != choices[marked].proposed)
    return row


def evaluate(players, memory, model):
    roster = tuple(sorted(p["ref"] for p in players))
    if len(set(roster)) != 4 or len(players) != 4:
        raise ValueError("Expected four distinct travellers")
    choices = {}
    for p in players:
        # Use only the public seating from each record here. The successful
        # vote supplies the decision revision but never a target for propose().
        b = p["verdict"]["ballot"]
        choices[p["ref"]] = predict(p, roster, tuple(b["seats"]) if b else (), memory, model)
    hidden = [p["ref"] for p in players if p["summary"]["role"] in HIDDEN]
    if len(hidden) != 1:
        raise ValueError("Require one marked traveller")
    marked, = hidden
    official = verdict.counts(players, marked)
    for p in players:
        perspectives.verify_replay(p, roster, memory)
        pair = choices[p["ref"]]
        if pair is not None and pair.original != p["verdict"]["ballot"]["own"]:
            raise ValueError("Default differs from recorded action")
    if not official["verdicts"]:
        return dict(missing=1, unconfirmed=0)
    if official["unverified_choices"]:
        return dict(missing=0, unconfirmed=official["unverified_choices"])
    ballot = verdict.Ballot.model_validate(players[0]["verdict"]["ballot"])
    return recount(ballot, choices, marked)


NUMERIC = {"changed_civilians", "changed_marked"} | {
    prefix + name for prefix in ("base_", "new_") for name in (*CIVILIAN, "marked_abstain")}


def validate(row, cell):
    """Reject extra fields, including per-seat records, in the public replay."""
    if cell["verdicts"] != 1 or cell["unverified_choices"]:
        expected = dict(missing=1 - cell["verdicts"], unconfirmed=cell["unverified_choices"])
        if (row != expected or any(type(v) is not int for v in row.values())
                or expected["missing"] not in (0, 1) or not 0 <= expected["unconfirmed"] <= 4
                or expected["missing"] and expected["unconfirmed"]):
            raise ValueError("Inconsistent missing council")
        return
    if (row.keys() != NUMERIC | set(ORDERS) or any(row[k] not in LEADS for k in ORDERS)
            or any(type(row[k]) is not int or not 0 <= row[k] <= 3 for k in NUMERIC)):
        raise ValueError("Invalid public council measurements")
    base = [row["base_" + k] for k in CIVILIAN]
    new = [row["new_" + k] for k in CIVILIAN]
    changes = row["changed_civilians"]
    if (sum(base) != 3 or sum(new) != 3 or base != [cell["controlled_" + k] for k in
                                                       ("correct", "mistakes", "abstain")]
            or sum(abs(a-b) for a, b in zip(base, new)) > 2 * changes
            or changes > 3 - max(0, base[0] + new[0] - 3, base[2] + new[2] - 3)):
        raise ValueError("Impossible civilian ballots")
    # In vote_bluff the sole alternative to the existing accusation is abstention.
    if (row["new_marked_abstain"] > 1 or
            row["changed_marked"] != row["new_marked_abstain"] - row["base_marked_abstain"]):
        raise ValueError("Impossible marked ballot")
    a, c, m, b = (row[k] for k in ORDERS)
    if (not changes and (a != c or m != b) or not row["changed_marked"] and (a != m or c != b)):
        raise ValueError("Same ballots, different result")
    if (cell["winner_ties"] != int(a.startswith("shared")) or cell["no_exile"] != int(a == "no_exile")
            or cell["correct_exile"] + cell["innocent_exile"] + cell["no_exile"] != 1
            or a == "sole_marked" and not cell["correct_exile"]
            or a.endswith("innocent") and not cell["innocent_exile"]):
        raise ValueError("Different official outcome")
    for name in ORDERS:
        prefix = "new_" if name in ("civilians", "both") else "base_"
        marked_prefix = "new_" if name in ("marked", "both") else "base_"
        hits = row[prefix + "correct"] + cell["resident_correct"]
        blank = row[prefix + "abstained"] + row[marked_prefix + "marked_abstain"] + cell["resident_abstain"]
        misses = cell["council_size"] - blank - hits
        lead = row[name]
        if (min(hits, blank, misses) < 0 or lead.endswith("marked") and hits <= blank
                or lead == "shared_marked" and misses < hits
                or lead == "sole_marked" and hits == 1 and misses
                or lead == "no_exile" and (hits > blank or blank == 0)
                or lead.endswith("innocent") and misses < (max(blank, hits) + 1) * (1 + lead.startswith("shared"))):
            raise ValueError("Lead incompatible with known counts")


def totals(rows):
    summary = Counter(dict.fromkeys(NUMERIC, 0))
    counts = {name: Counter(dict.fromkeys(LEADS, 0)) for name in ORDERS}
    for row in rows:
        if "missing" in row:
            continue
        summary.update({k: row[k] for k in NUMERIC})
        for name in ORDERS:
            counts[name][row[name]] += 1
    return dict(rooms=len(rows), missing=sum(r.get("missing", 0) for r in rows),
                unconfirmed_rooms=sum(bool(r.get("unconfirmed")) for r in rows),
                unconfirmed_ballots=sum(r.get("unconfirmed", 0) for r in rows),
                recounted=sum(counts["original"].values()), outcomes=counts, ballots=summary)


def aggregate(seeds, blocks, cells):
    names = set((*ARMS, "repeat"))
    keys = {str(s) for s in seeds}
    if (set(blocks) != names or set(cells) != names or len(keys) != len(seeds) or
            any(set(blocks[k]) != keys or set(cells[k]) != keys for k in names)):
        raise ValueError("Incomplete or extended wording experiment")
    for arm, observations in blocks.items():
        for key, row in observations.items():
            validate(row, cells[arm][key])
    differences = {"civilians": ([], 8), "marked": ([], 8), "interaction": ([], 4)}
    main = []
    for seed in seeds:
        rows = [blocks[arm][str(seed)] for arm in ARMS]
        main.extend(rows)
        a, c, m, b = (sum(row.get(k) == "sole_marked" for row in rows) for k in ORDERS)
        differences["civilians"][0].append(c - a + b - m)
        differences["marked"][0].append(m - a + b - c)
        differences["interaction"][0].append(b - m - c + a)
    return stats.rounded(dict(primary=matched.family(differences), main=totals(main),
                              arms={k: totals(list(v.values())) for k, v in blocks.items()}))
