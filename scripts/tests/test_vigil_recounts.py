from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_substitutions as study
import vigil_matrix

from actor_research import artifacts as files, verdict


@pytest.mark.parametrize("slug", study.PANELS)
def test_replay_all_starts_including_lost_receipts(slug):
    plan = vigil_matrix.Panel.model_validate(files.read_json(study.vigil_analysis.BASE /
                                                           f"experiments/vigil-social/{slug}.json"))
    raw, cells, totals = {}, {}, {}
    for arm in plan.arms:
        raw[arm], cells[arm] = {}, {}
        total = Counter(dict.fromkeys(verdict.METRICS, 0))
        for i, seed in enumerate(plan.seeds):
            absent = int(i % 3 == 0)
            lost = int(i % 3 == 1)
            cell = dict.fromkeys(verdict.METRICS, 0)
            cell.update(verdicts=1 - absent, unverified_choices=lost, controlled_abstain=3 * (1 - absent),
                        council_size=4 * (1 - absent), no_exile=1 - absent, ending_fallen=1)
            cells[arm][str(seed)] = cell
            total.update(cell)
            if absent or lost:
                raw[arm][str(seed)] = dict(missing=absent, unconfirmed=lost)
            else:
                row = dict.fromkeys(study.substitutions.ORDERS, "no_exile")
                row.update(dict.fromkeys(study.substitutions.NUMERIC, 0))
                row.update(base_abstained=3, new_abstained=3, base_marked_abstain=1, new_marked_abstain=1)
                raw[arm][str(seed)] = row
        totals[arm] = dict(counts=dict(total, verdict_games=len(plan.seeds)))
    other, = set(study.PANELS) - {slug}
    with pytest.raises(ValueError, match="all 80"):
        study.calculate(other, plan, raw, cells, totals)
    result = study.calculate(slug, plan, raw, cells, totals)
    assert {r["assignments"] for r in result["primary"].values()} == {65536}
    assert result["main"]["rooms"] == 64 and result["main"]["recounted"] == 20
    assert result["main"]["unconfirmed_ballots"] == 20 and result["main"]["missing"] == 24
    assert result["arms"]["repeat"]["rooms"] == 16
    totals["formal"]["counts"]["resident_correct"] += 1
    with pytest.raises(ValueError, match="totals"):
        study.calculate(slug, plan, raw, cells, totals)
    with pytest.raises(ValueError, match="wording"):
        study.design("transfer")


def test_fixed_model_and_disjoint_training_set(monkeypatch):
    def measure(players, memory, model):
        assert players == [] and memory == "evidence"
        return model.choose("vote_bluff", ("accused", "abstain"))

    monkeypatch.setattr(study.substitutions, "evaluate", measure)
    config = files.read_json(study.FIT / "config.json")
    cfg = dict(memory="evidence", seeds=[1800], build=config["build"])
    with pytest.raises(ValueError, match="distinct assembly"):
        study.collect(1800, "formal", [], cfg)
    cfg["build"] = dict(assembly="held-out")
    assert study.collect(1800, "formal", [], cfg) == "abstain"
    with pytest.raises(ValueError, match="Wrong room"):
        study.collect(1801, "formal", [], cfg)
