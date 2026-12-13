"""Separate later speech and observations on the same private Vigil histories."""
from __future__ import annotations

from math import isfinite
import sys

from actor_research import horizons, perspectives, stats
from actor_vigil import dialogue, events, social_memory
import vigil_analysis
import vigil_cutoff as cutoff
import vigil_results

PANELS = cutoff.PANELS
SOURCES = ("words", "sights")
LATER_JOBS = ("approach", "rescue", "return", "answer", "shelter")
FOLLOW = (*LATER_JOBS, "other", "none")
COUNTS = ("switch", "from_none", "correct", "wrong", "cleared", "again", "same_revision", "later_success")
FIELDS = (*COUNTS, *FOLLOW)
# Bit 0 denotes a match from speech alone and bit 1 from sights alone.
MATCHES = ("neither_match", "words_match", "sights_match", "both_match")
EXTRA = ("words_only", "sights_only", "next_ballot", "overheard", "aside", "transform", *MATCHES)


def design(panel):
    cutoff.design(panel)
    return dict(study="vigil.later.v1", panel=panel, cutoff="confirmed_vote_revision", day=1,
                population="all_controlled_villagers", order="first_threshold_change",
                jobs="first_strictly_later_revision", sources=list(SOURCES))


def measure(row, player, roster, memory, marked):
    actions, receipts = player["actions"], player["events"]
    if (any(e["number"] != n for n, e in enumerate(receipts, 1))
            or any(type(a["revision"]) is not int or type(a["ok"]) is not bool for a in actions)
            or any(a["revision"] > b["revision"] for a, b in zip(actions, actions[1:]))):
        raise ValueError("Incomplete or unordered trajectory")
    # The parent audit has established a unique confirmed first vote,
    # receipt semantics and replay agreement at both endpoints.
    vote, = [a for a in actions if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
    at = vote["revision"]
    row["next_ballot"] += any(a["revision"] > at and a["goal"] == "vote" and a["ok"] for a in actions)
    def estimate(history):
        return perspectives.inference(player["ref"], roster, history, memory)
    prefix = [e for e in receipts if e["revision"] <= at]
    late = receipts[len(prefix):]
    early = estimate(prefix)
    final = estimate(receipts) if late else early
    matches = 0
    for i, source in enumerate(SOURCES):
        extra = [e for e in late if (e["voice"] in events.SIGHTS) == (source == "sights")]
        replay = estimate(prefix + extra) if extra else early
        row[source + "_only"] += replay.brier(marked)
        if replay.difference(final) <= cutoff.EPS ** 2:
            matches |= 1 << i
    if abs(early.brier(marked) - final.brier(marked)) > cutoff.EPS:
        row[MATCHES[matches]] += 1
    changes = [e for e in late if e["suspect_before"] != e["suspect_after"]]
    if not changes:
        return
    first = changes[0]
    source = "sights" if first["voice"] in events.SIGHTS else "words"
    counts = row[source]
    counts["switch"] += 1
    counts["again"] += len(changes) > 1
    counts["from_none"] += not first["suspect_before"]
    counts["same_revision"] += any(a["revision"] == first["revision"] for a in actions)
    who = first["suspect_after"]
    counts["correct" if who == marked else "wrong" if who else "cleared"] += 1
    row["overheard"] += first["overheard"]
    row["aside"] += first["voice"] == "aside"
    row["transform"] += first["voice"] == "sight_change"
    next_job = next((a for a in actions if a["revision"] > first["revision"]), None)
    if next_job:
        name = next_job["goal"]
        counts[name if name in LATER_JOBS else "other"] += 1
        counts["later_success"] += next_job["ok"]
    else:
        counts["none"] += 1


def collect(seed, name, players, cfg):
    baseline = cutoff.collect(seed, name, players, cfg)
    if baseline["scored"] != baseline["viewers"]:
        raise ValueError("Every civilian must have a complete first vote")
    roster = tuple(sorted(p["ref"] for p in players))
    marked, = [p["ref"] for p in players if p["summary"]["role"] != "villager"]
    row = dict.fromkeys(EXTRA, 0)
    row["cutoff"] = baseline
    row.update({source: dict.fromkeys(FIELDS, 0) for source in SOURCES})
    for p in players:
        if p["ref"] != marked:
            measure(row, p, roster, cfg["memory"], marked)
    return stats.rounded(row, digits=9)


def validate(row):
    if row.keys() != set(("cutoff", *EXTRA, *SOURCES)):
        raise ValueError("Invalid late measurements")
    base = row["cutoff"]
    n, later = base["scored"], base["with_later"]
    if (not n or n != base["viewers"]
            or any(type(row[k]) is not int or not 0 <= row[k] <= n for k in EXTRA[2:])):
        raise ValueError("Partial watch or counts out of range")
    for source in SOURCES:
        error, c = row[source + "_only"], row[source]
        if (type(error) not in (float, int) or not isfinite(error) or not 0 <= error <= 2*n
                or abs(error-base["at_vote"]) > 2*later+cutoff.EPS):
            raise ValueError("Impossible replay error")
        if c.keys() != set(FIELDS) or type(c["switch"]) is not int:
            raise ValueError("Invalid source totals")
        turns = c["switch"]
        if (any(type(c[k]) is not int or not 0 <= c[k] <= turns for k in FIELDS)
                or c["correct"] + c["wrong"] + c["cleared"] != turns
                or c["from_none"] + c["cleared"] > turns
                or sum(c[k] for k in FOLLOW) != turns or c["later_success"] + c["none"] > turns):
            raise ValueError("Unreconciled first transitions")
    words, sights = row["words"]["switch"], row["sights"]["switch"]
    if (words + sights > later or row["overheard"] + row["aside"] > words or row["transform"] > sights):
        raise ValueError("Source counts disagree with personal histories")
    if sum(row[k] for k in MATCHES) != base["improved"] + base["worsened"]:
        raise ValueError("Changed beliefs are missing or double counted")


def summarize(rows):
    rows = tuple(rows)
    if not rows:
        raise ValueError("No rooms")
    for row in rows:
        validate(row)
    baseline = cutoff.summary([r["cutoff"] for r in rows])
    result = {k: sum(r[k] for r in rows) for k in EXTRA}
    n = baseline["viewers"]
    first, last = baseline["at_vote"], baseline["at_end"]
    words, sights = result["words_only"], result["sights_only"]
    # Mean marginal reductions in squared error under the two possible
    # inclusion orders. Histories, game outcomes and downstream words stay fixed.
    result.update(rooms=len(rows), viewers=n, with_later=baseline["with_later"], at_vote=first, at_end=last,
                  words_credit=(first-words+sights-last)/(2*n),
                  sights_credit=(first-sights+words-last)/(2*n))
    for source in SOURCES:
        result[source] = {k: sum(r[source][k] for r in rows) for k in FIELDS}
    return result


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    nested = {a: {s: r["cutoff"] for s, r in rows.items()} for a, rows in blocks.items()}
    cutoff.calculate(panel, plan, nested, cells, totals)
    arms = {a: summarize(rows.values()) for a, rows in blocks.items()}
    pooled = summarize(r for rows in blocks.values() for r in rows.values())
    return stats.rounded(dict(arms=arms, pooled=pooled), digits=9)


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(cutoff, horizons, perspectives, stats, dialogue, events, social_memory, vigil_results))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__])
