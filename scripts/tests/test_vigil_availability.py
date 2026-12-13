"""Supply and need can occur in the same watch without a feasible exchange."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_availability as study


def rows(a=(), b=(), c=()):
    people = [dict(ref=i, stock=data, summary=dict(role="villager" if i < 4 else "werewolf"))
              for i, data in enumerate((a, b, c, ()), 1)]
    return study.collect(7, "arm", people, {"stock": True})


def counts(n=0, speak=0, close=0):
    return dict(stock_pairs=n, talk_pairs=speak, close_pairs=close)


NEED = (10, 1, "need", [2])
SUPPLY = (10, 1, "supply", [1])


@pytest.mark.parametrize(("a", "b", "level", "actual"), [
    ([], [SUPPLY], 0, counts()),
    ([NEED, (11, 1, "supply", [2])], [], 1, counts()),
    ([NEED], [(11, 2, "supply", [1])], 2, counts()),
    ([NEED], [(11, 1, "supply", [1])], 3, counts()),
    ([NEED], [(10, 1, "supply", [])], 4, counts(1)),
    ([NEED], [(10, 1, "supply", [-1])], 5, counts(1, 1)),
    ([NEED], [SUPPLY], 6, counts(1, 1, 1)),
])
def test_relax_only_one_requirement_at_a_time(a, b, level, actual):
    sample = rows(a, b)
    assert [sample[k] for k in study.FLAGS] == [int(i < level) for i in range(len(study.FLAGS))]
    study.validate(sample, actual)


def test_a_nearby_listener_is_not_necessarily_the_other_person():
    sample = rows([(10, 1, "need", [3])], [(10, 1, "supply", [4])])
    assert sample["need_contact"] == sample["supply_contact"] == sample["same_revision"] == 1
    assert not sample["mutual_speech"] and not sample["mutual_contact"]
    study.validate(sample, counts(1))


def test_collapse_repeated_views_and_pairs_without_exposing_names_or_times():
    sample = rows([NEED, (11, 1, "need", [2])], [SUPPLY, (11, 1, "supply", [1])],
                  [(10, 1, "supply", [])])
    study.validate(sample, counts(2, 1, 1))
    assert sample["supply_samples"] == 3 and sample["need_samples"] == 2
    assert sample["supply"] == sample["need"] == 1
    assert "ref" not in sample and max(sample.values()) == 3


@pytest.mark.parametrize("change", [
    dict(supply=-1), dict(need=2), dict(need=True), dict(need_samples=0), dict(supply_contact=0),
    dict(supply_speech=0), dict(need_samples=2.5), dict(same_day=0), dict(mutual_speech=0),
    dict(untrusted=4), dict(same_revision=0), dict(both=0),
])
def test_no_impossible_public_counts(change):
    with pytest.raises(ValueError):
        study.validate(dict(rows([NEED], [SUPPLY]), **change), counts(1, 1, 1))


def test_replay_keeps_empty_watches_and_compares_both_score_levels():
    plan = SimpleNamespace(arms=dict(a=SimpleNamespace(stock=True)), seats=4, seeds=[7, 8])
    blocks = {"a": {"7": rows([NEED], [SUPPLY]), "8": rows()}}
    cells = {"a": {"7": counts(1, 1, 1), "8": counts()}}
    totals = {"a": {"counts": dict(counts(1, 1, 1), games=2)}}

    def run():
        return study.calculate("sharing", plan, blocks, cells, totals)["arms"]["a"]

    result = run()
    assert result["rooms"] == 2 and result["same_revision"] == 1
    cells["a"]["7"].update(stock_pairs=2)
    with pytest.raises(ValueError, match="available pairs"):
        run()
    cells["a"]["7"].update(stock_pairs=0)
    with pytest.raises(ValueError, match="score"):
        run()
    del blocks["a"]["8"]
    with pytest.raises(ValueError, match="Missing"):
        run()
