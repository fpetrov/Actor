import math

import pytest

from actor_autonomy.conditional import Consensus, Match, Model, Observation, fit, pool


A, B, C = (1, 0, 0), (0, 1, 0), (0, 0, 1)
NAMES = ("carries", "stuck", "easy")


def test_can_train_on_reordered_choices_and_pool_exactly():
    examples = [
        Observation((A, B, C), 0, 13), Observation((B, C, A), 2),
        Observation((C, A), 0, 3), Observation((C, A, B), 2),
    ]
    model = fit(NAMES, examples)
    assert len(pool(examples)) == 3
    assert model == fit(NAMES, pool(reversed(examples)))
    assert model == Model.restore(model.export())
    a, b, c = model.probabilities((A, B, C))
    assert math.isclose(a+b+c, 1) and a > c > b
    assert (c, a, b) == model.probabilities((C, A, B))
    assert model.probabilities((A, A)) == (.5, .5)


def test_no_identity_for_repeated_features_or_exposure_to_labels_at_inference():
    first = Observation((C, C, A), 0)
    second = Observation((C, A, C), 2)
    a, = pool([first, second])
    assert a.count == 2 and a.rows[a.label] == C
    model = fit(NAMES, [first, second])
    assert model.probabilities((A, C, C))[1] == model.probabilities((A, C, C))[2]
    assert set(model.export()) == {"spec", "columns", "weights"}


def test_fit_converges_to_the_regularized_optimum_for_one_column():
    # Derivative for a binary row is sigmoid(w) - 0.8 + penalty*w.
    x = ((1,), (0,))
    model = fit(("loaded",), [Observation(x, 0, 8), Observation(x, 1, 2)])
    p = model.probabilities(x)[0]
    assert .75 < p < .8 and math.isclose(p + .02 * model.weights[0], .8, abs_tol=1e-10)


@pytest.mark.parametrize("rows", [
    [A, B], (A,), (A,)*33, (A, (1,)), ((0.,), (1,)), ((), ()), ((0,)*65,)*2, (A, [-1, 0, 1]),
])
def test_impossible_masks_rejected(rows):
    with pytest.raises(ValueError):
        Observation(rows, 0)


def test_rejects_nonfinite_or_unbounded_training_and_changed_columns():
    example = Observation((A, B), 0)
    for kwargs in ({"l2": float("inf")}, {"l2": 0}, {"iterations": True}, {"iterations": 4097}):
        with pytest.raises(ValueError):
            fit(NAMES, [example], **kwargs)
    for names in ((), ("a",), ("a", "a", "b"), ("n y", "a", "b")):
        with pytest.raises(ValueError):
            fit(names, [example])
    for observations in ([], [example] * 8193, [Observation((A, B), 0, 1_000_000), example]):
        with pytest.raises(ValueError):
            fit(NAMES, observations)
    with pytest.raises(ValueError):
        Observation((A, B), True)
    for weights in ((True,), (float("nan"),), (101,)):
        with pytest.raises(ValueError):
            Model(("x",), weights)
    with pytest.raises(ValueError):
        Model.restore({"columns": ["x"], "weights": [1.], "spec": "other"})

def test_consensus_inspects_the_entire_option_set_and_never_uses_seat_order():
    table = Consensus(NAMES, [Observation((A, B, C), 1, 4), Observation((B, C, A), 0)], minimum=5)
    assert table.match((A, B, C)) == Match(1, "supported", 5)
    assert table.match((C, A, B)) == Match(2, "supported", 5)
    for other in ((A, B), (A, B, B), (A, B, C, A)):
        assert table.match(other) == Match(None, "unseen", 0)


def test_consensus_rejects_twin_labels_conflicting_outcomes_and_rare_examples():
    table = Consensus(NAMES, [Observation((A, B, B), 1, 7), Observation((A, B), 0, 4),
                              Observation((A, B, C), 1, 9), Observation((C, B, A), 0)], minimum=5)
    assert table.match((B, A, B)) == Match(None, "ambiguous", 7)
    assert table.match((A, B)) == Match(None, "rare", 4)
    assert table.match((A, B, C)) == Match(None, "conflicting", 10)


@pytest.mark.parametrize("bad", [True, 0, -3, 1.2, 1000001])
def test_consensus_rejects_invalid_counts_and_dimensions(bad):
    examples = [Observation((A, B), 0)]
    with pytest.raises(ValueError):
        Consensus(NAMES, examples, minimum=bad)
    with pytest.raises(ValueError):
        Consensus(NAMES[:2], examples, minimum=1)
    with pytest.raises(ValueError):
        Consensus(NAMES, [], minimum=1)
