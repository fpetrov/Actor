"""Paired prompt controls with equal prior chance for every candidate."""
from collections import Counter
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_balanced as trial

Block = trial.balanced.Block


@pytest.mark.parametrize("options,target", [
    (("a", "b"), (0, 0)), (("a", "b"), (0, True)), (("a", "a"), (0, 1)),
    (("a", "b"), (0, 2)), (("a", ""), (0, 1)), (("a",), (0,)),
])
def test_every_option_is_correct_once(options, target):
    with pytest.raises(ValueError):
        Block(options, target)


def test_conditional_reference_counts_ties_and_arbitrary_repeated_outputs():
    b = Block(("a", "b", "c"), (1, 2, 0))
    first = trial.balanced.evaluate([(b, [0, 0, 0])])
    assert first["surplus"] == first["varied"] == 0 and first["upper_tail"] == 1.
    predictions = ([1, 2, 2], [1, 2, 0], [0, 0, 1])
    observed = trial.balanced.evaluate([(b, a) for a in predictions])
    scores = [sum(x == y for a, targets in zip(predictions, orders, strict=True)
                  for x, y in zip(a, targets, strict=True))
              for orders in product(permutations(b.correct), repeat=3)]
    assert observed["upper_tail"] == sum(n >= observed["correct"] for n in scores) / len(scores)
    assert observed["perfect"] == 1 and observed["varied"] == 3
    for args in ([], [(b, [])], [(b, [0, 1, -1])]):
        with pytest.raises(ValueError):
            trial.balanced.evaluate(args)


def test_all_one_hundred_four_questions_are_fresh_and_have_balanced_menus():
    groups = trial.tasks()
    assert len(groups) == 32 and groups == trial.tasks()
    assert len({c.question for g in groups for c in g}) == 104
    for g in groups:
        block = Block(g[0].options, tuple(c.target for c in g))
        assert all(c.options == block.options and c.group == g[0].group for c in g)
        assert all(v == 1 for v in Counter(block.correct).values())
        if g[0].group == "likelihood":
            assert all(len(v) == 2 and v.isnumeric() for v in block.options)


def test_pivotal_and_likelihood_targets_match_independent_enumeration():
    for score, counts in trial.ballot_sets().items():
        for x, y, z in counts:
            total = 0
            for vote, tiebreak in product("XY-", "XY"):
                bins = {"X": x, "Y": y, "-": z}
                bins[vote] += 1
                total += bins["X"] > bins["-"] and max("XY", key=lambda who: (bins[who], who == tiebreak)) == "X"
            assert score == total
    for rates, who in product(trial.RATES, "ABC"):
        expected = tuple(Fraction(str(p)) for p in rates)
        for score, alternatives in trial.posterior_sets(rates, who).items():
            for statements in alternatives:
                weights = dict.fromkeys("ABC", Fraction(1, 3))
                for person in weights:
                    for speaker, accused, verdict in statements:
                        rate = expected[int(person != speaker)]
                        weights[person] *= rate if (accused == person) == verdict else 1 - rate
                assert score == round(100 * weights[who] / sum(weights.values()))


def simulated():
    def item(c):
        scores = [-1.-i for i in range(len(c.options))]
        bare = dict(prefix=5, scores=scores, seconds=.1)
        return dict(direct=0, direct_s=.2, direct_tokens=10, neutral=bare.copy(),
                    conditional=bare.copy(), lengths=[1] * len(scores))
    return [[item(c) for c in g] for g in trial.tasks()]


def test_context_free_scorer_gains_nothing_even_when_it_likes_a_short_action():
    data = simulated()
    result = trial.report(data)
    for key in trial.ARMS:
        row = result["scores"]["all"][key]
        assert row["correct"] == 32 and not row["surplus"] and not row["varied"]
    with pytest.raises(ValueError):
        trial.report(data[:-1])
    data[0][0]["neutral"]["scores"][0] -= .1
    with pytest.raises(ValueError, match="neutral"):
        trial.report(data)
