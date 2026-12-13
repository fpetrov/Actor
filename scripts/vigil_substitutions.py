"""Change one side's ballots at a time in the fixed first councils of the wording experiment."""
from __future__ import annotations

from collections import Counter
import sys

from actor_autonomy import learning
from actor_research import artifacts, horizons, matched, perspectives, stats, substitutions, verdict
from actor_vigil import counsel, dialogue, events, social_learning, social_memory
import vigil_analysis
import vigil_audit
import vigil_debrief
import vigil_guides
import vigil_matrix

SEEDS = {"verdict": tuple(range(1800, 1816)), "verdict-minute": tuple(range(2700, 2716))}
PANELS = tuple(SEEDS)
FIT = vigil_analysis.BASE / "docs/research/results/vigil-social-fit"


def verify_transfer(root):
    """Calibrate against actual decisions on the earlier 48 games. Never infer their totals."""
    scores = FIT.parent / "vigil-transfer"
    config = artifacts.read_json(scores / "config.json")
    plan = vigil_matrix.Panel.model_validate(config["panel"])
    vigil_audit.audited_panel(root, scores, FIT.parent / "vigil-transfer-logs", plan)
    model = vigil_guides.Bundle("transfer_ballot", fitted=FIT, build=config["build"],
                                seats=plan.seats, test=plan.seeds).model

    def check(_seed, arm, players, cfg):
        roster = tuple(sorted(p["ref"] for p in players))
        count = Counter()
        for p in players:
            # The old study retained traveller seats only. This suffices
            # when no resident testimony could have supplied a candidate.
            if any(e["source"] not in roster and e["intent"] in dialogue.IDENTIFICATIONS
                   for e in p["events"] if e["day"] == 1 and e["phase"] != "night"):
                raise ValueError("A resident's seat might be needed")
            pair = substitutions.predict(p, roster, roster, cfg["memory"], model)
            perspectives.verify_replay(p, roster, cfg["memory"])
            learned = arm in ("ballot", "both")
            actions = [a["target"] for a in p["actions"] if a["goal"] == "vote" and a["day"] == 1 and a["ok"]]
            if pair is None or actions != [pair.proposed if learned else pair.original]:
                raise ValueError("Policy replay and live ballot differ")
            count["verified"] += 1
            if learned and pair.proposed != pair.original:
                count["civilian" if p["summary"]["role"] == "villager" else "marked"] += 1
        return count

    _, data = vigil_debrief.blocks(root, scores, check)
    return {a: dict(sum(rows.values(), Counter())) for a, rows in data.items()}


def design(panel):
    if panel not in PANELS:
        raise ValueError("Not the registered wording experiment")
    return dict(study="vigil.substitutions.v1", panel=panel, fit_sha256=vigil_guides.ORIGIN,
                weights_sha256=vigil_guides.WEIGHTS, situations_sha256=vigil_guides.SITUATIONS,
                guide="transfer_ballot", seats=4, seeds=list(SEEDS[panel]))


def collect(seed, name, players, cfg):
    seeds = next((group for group in SEEDS.values() if seed in group), None)
    if not seeds or cfg["seeds"] != [seed] or cfg["memory"] != "evidence":
        raise ValueError("Wrong room or memory model")
    bundle = vigil_guides.Bundle("transfer_ballot", fitted=FIT, build=cfg["build"], seats=4, test=seeds)
    return substitutions.evaluate(players, cfg["memory"], bundle.model)


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    seeds = SEEDS[panel]
    if (plan.seats != 4 or tuple(plan.seeds) != seeds or plan.reference != "formal"
            or set(plan.arms) != set(blocks) or totals.keys() != blocks.keys()):
        raise ValueError("Require all 80 four-traveller trials")
    for arm in plan.arms:
        counts = totals[arm]["counts"]
        if (counts["verdict_games"] != len(seeds) or any(
                counts[k] != sum(c[k] for c in cells[arm].values()) for k in verdict.METRICS)):
            raise ValueError("Vote totals differ from scored panel")
    return substitutions.aggregate(seeds, blocks, cells)


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(substitutions, verdict, perspectives, horizons, matched, stats, counsel, events,
                                    dialogue, social_memory, social_learning, learning, vigil_guides))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__], default="verdict")
