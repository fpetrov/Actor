from itertools import permutations
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_corroboration as lab
from actor_autonomy.conditional import Consensus, Model, Observation


COLS = lab.policy.COLUMNS
N = len(COLS)
A, B, C = (1,) + (0,) * (N-1), (0, 1) + (0,) * (N-2), (0,) * N
ROWS = (A, B, C)


def guard(observed=0):
    support = Consensus(COLS, [Observation(ROWS, observed, 6)], minimum=5)
    model = Model(COLS, (2.,) + (0.,) * (N-1))
    return lab.policy.Policies(model, support, .64, .90)


def test_no_method_except_unrestricted_can_override_an_established_vote_including_index_zero():
    g = guard()
    for rows in permutations(ROWS):
        for choice in range(3):
            proposals, _ = g.compare(rows, choice)
            assert proposals["automatic"] == rows.index(A)
            assert all(v == choice for k, v in proposals.items() if k != "automatic")
        choices, _ = g.compare(rows, None)
        assert choices["guarded"] == choices["unanimous"] == choices["additional"] == rows.index(A)
        assert choices["high"] is None


def test_guards_can_disagree_or_refuse_an_unseen_pattern():
    proposals, status = guard(1).compare(ROWS, None)
    assert status == "supported" and proposals["guarded"] is None and proposals["unanimous"] == 1
    choices, status = guard().compare((A, C, C), None)
    assert status == "unseen" and choices["additional"] == 0 and choices["guarded"] is None
    with pytest.raises(ValueError):
        guard().compare(ROWS, True)


def test_anonymous_counts_sort_markings_and_keep_truth_out_of_predictions():
    variants = [lab.key(rows, rows.index(B), rows.index(A)) for rows in permutations(ROWS)]
    assert len(set(variants)) == 1
    for truth in (0, 1, 2):
        rows, vote, target = lab.decode(list(lab.key(ROWS, None, truth)))
        choices, _ = guard().compare(rows, vote)
        assert rows[choices["guarded"]] == A and rows[target] == ROWS[truth]


def test_restore_the_original_comparison_before_measuring_any_supplement():
    record = [[list(lab.key(ROWS, None, 0)), 2]]
    base = dict(included=2, models={"evidence": {"abstained": 2}, "attributed": {"correct": 2}})
    result = lab.block(guard(), record, base)
    assert result["methods"]["guarded"]["correct"] == 2
    base["models"]["attributed"]["mistaken"] = 1
    with pytest.raises(ValueError):
        lab.block(guard(), record, base)
    with pytest.raises(ValueError):
        lab.block(guard(), record * 2, base)


@pytest.mark.parametrize("row", [[""] * 3, ["0" * (N+2)] * 3, ["1" * (N+2)] * 3,
                                 ["0" * (N+2)] * 4, ["name", "time", "player"]])
def test_fail_on_unknown_data_or_ambiguous_truth(row):
    with pytest.raises(ValueError):
        lab.decode(row)
