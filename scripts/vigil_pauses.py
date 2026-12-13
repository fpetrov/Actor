"""Retrospective opportunities in agent-only first-day speech. No raw words, roles or private turns."""
from collections import Counter
from dataclasses import replace
from itertools import groupby, permutations, product
import math
import sys

from actor_research import council_time
from actor_vigil import dialogue, discussion, social_memory
import vigil_analysis

PANELS = ("verdict-minute",)
SEEDS = tuple(range(2700, 2716))
ARMS = ("formal", "plain_village", "plain_monster", "plain_both", "repeat")
NAMED = {"accuse", "report", "defend", "object", "relay"}
UNNAMED = {"deny", "challenge", "confirm", "ask"}
TIMES = (23, 26, 30, 34, 37)


def design(panel):
    if panel not in PANELS:
        raise ValueError("Expected the one-minute wording study")
    return dict(study="vigil.pauses.v1", panel=panel, prospective=False, seats=4,
                second=30, sensitivity=list(TIMES), quiet_ms=9500, ties="all equal-ms permutations",
                scope="successful first-day traveller decisions only")


def collect(seed, name, players, cfg):
    if (seed not in SEEDS or name not in ARMS or cfg["seeds"] != [seed]
            or cfg["discussion_seconds"] != 60 or len(players) != 4):
        raise ValueError("Unexpected room")
    council_time.counts(players)
    # Re-index by controller position, with no actor IDs, user handles,
    # votes, individual beliefs, private actions or participant roles.
    refs = {p["ref"]: i for i, p in enumerate(players, 1)}
    if len(refs) != 4 or not all(type(ref) is int and ref > 0 for ref in refs):
        raise ValueError("Inconsistent participant count")
    turns = []
    for i, p in enumerate(players, 1):
        for s in p["speech"]:
            if s["day"] == 1 and s["phase"] == "discussion" and s["status"] == "succeeded":
                if (type(s["target"]) is not int or s["target"] or type(s["subject"]) is not int
                        or s["subject"] and s["subject"] not in refs):
                    raise ValueError("Expected only public traveller references")
                turns.append([s["discussion_ms"], i, s["choice"], refs.get(s["subject"], 0)])
    return sorted(turns)


def restore(turns, cell):
    """Require the three time bins, speaker count and endorsement count in that watch."""
    if type(turns) is not list or len(turns) > 16:
        raise ValueError("Expected a bounded council")
    floor = []
    seen = Counter()
    previous = (-1, 0)
    for i, row in enumerate(turns, 1):
        if type(row) is not list or len(row) != 4:
            raise ValueError("Unexpected row shape")
        t, actor, label, subject = row
        if (type(t) is not int or type(actor) is not int or type(subject) is not int or type(label) is not str
                or not 0 <= t <= 60_000 or actor not in (1, 2, 3, 4) or (t, actor) <= previous
                or label not in NAMED | UNNAMED
                or (label in NAMED and (not 1 <= subject <= 4 or subject == actor))
                or (label in UNNAMED and subject)):
            raise ValueError("Invalid council token or decision order")
        previous = t, actor
        seen[actor] += 1
        if seen[actor] > 4:
            raise ValueError("Speech budget exceeded")
        note = dialogue.Statement(label, actor if label == "deny" else subject)
        floor.append(social_memory.Receipt(i, 1, t / 1000, "council", actor, 0, note))
    late = [r for r in floor if r.when >= 23]
    checks = dict(clock_lines=len(floor), early_lines=len(floor) - len(late),
                  middle_lines=sum(r.when < 48 for r in late), final_lines=sum(r.when >= 48 for r in late),
                  late_endorsements=sum(r.intent == "accuse" for r in late),
                  late_speakers=len({r.speaker for r in late}))
    if any(type(cell.get(k)) is not int or cell[k] != v for k, v in checks.items()):
        raise ValueError("Published clock and question history disagree")
    return floor


def opportunity(floor, second):
    rows = [r for r in floor if r.when <= second]
    if not rows:
        return "empty"
    if second - rows[-1].when < 9.5:
        return "recent"
    target = discussion.unfinished(rows, {1, 2, 3, 4})
    if not target:
        return "no_question"
    intent, turn = target
    if intent == "ask_basis":
        return "why"
    return "denial" if turn.intent == "deny" else "defence"


def alternatives(floor, second):
    """Equal decision stamps do not tell us which speaker a listener heard first."""
    groups = [list(rows) for _, rows in groupby((r for r in floor if r.when <= second), key=lambda r: r.when)]
    count = math.prod(math.factorial(len(g)) for g in groups)
    if count > 1000:
        raise ValueError("Excessive simultaneous turns for this study")
    if count == 1:
        return {opportunity(floor, second)}, False
    labels = set()
    for order in product(*(permutations(group) for group in groups)):
        history = [r for group in order for r in group]
        labels.add(opportunity([replace(r, number=i) for i, r in enumerate(history, 1)], second))
    return labels, True


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    if (tuple(plan.seeds) != SEEDS or plan.seats != 4 or plan.reference != "formal"
            or any(set(data) != set(ARMS) for data in (plan.arms, blocks, cells, totals))):
        raise ValueError("Expected all five wording conditions")
    buckets = ["empty", "recent", "no_question", "why", "denial", "defence"]

    def tally(floors):
        report = {}
        for second in TIMES:
            votes = Counter(opportunity(floor, second) for floor in floors)
            variants = [alternatives(floor, second) for floor in floors]
            kinds = {"why", "defence", "denial"}
            report[str(second)] = dict(rooms=len(floors), basis_only=votes["why"],
                either=votes["why"] + votes["denial"] + votes["defence"],
                tied=sum(tied for _, tied in variants),
                ambiguous_label=sum(len(outcomes) > 1 for outcomes, _ in variants),
                always=sum(outcomes <= kinds for outcomes, _ in variants),
                possible=sum(bool(outcomes & kinds) for outcomes, _ in variants),
                **{name: votes[name] for name in buckets})
        return report

    arms, main = {}, []
    for name in ARMS:
        keys = [str(seed) for seed in SEEDS]
        if set(blocks[name]) != set(keys) or set(cells[name]) != set(keys):
            raise ValueError("Missing a paired start")
        floors = [restore(blocks[name][k], cells[name][k]) for k in keys]
        if sum(map(len, floors)) != totals[name]["counts"]["clock_lines"]:
            raise ValueError("Speech differs from the published panel")
        arms[name] = tally(floors)
        if name != "repeat":
            main.extend(floors)
    return dict(arms=arms, main=tally(main))


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(council_time, dialogue, discussion, social_memory))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__], default="verdict-minute")
