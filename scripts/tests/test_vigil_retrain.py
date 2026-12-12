from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_retrain as fit


def rooms():
    return [
        [["ask", "ask", "", 0, 1, 1], ["ask", "silence", "", 0, -1, 1]],
        [["ask", "ask", "ask", 0, 0, 1], ["ask", "ask", "", 0, 1, 1],
         ["ask", "silence", "", 0, -1, 1]],
        [["ask", "ask", "", 0, 1, 1], ["ask", "silence", "", 0, -1, 1]],
    ]


def examples():
    return sorted(sorted(rows) for rows in rooms())


def test_roundtrip_is_independent_of_seed_order_and_player_grouping():
    records = examples()
    games = fit.unpack(records, 3)
    reverse = [[[e] for e in reversed(rows[0])] for rows in reversed(games)]
    assert fit.pack(reverse) == records
    model = fit.learn.Returns().fit(games)
    assert fit.compare(fit.learn.Returns().fit(reverse), model) == 0
    assert fit.choices(model)["ask"] == "ask"
    report = fit.stress(games, model)
    assert report["stable"] == ["ask"] and report["stable_examples"] == 7


@pytest.mark.parametrize("change", [
    lambda data: data[0][0].append("speaker"),
    lambda data: data[0][0].__setitem__(1, "unavailable"),
    lambda data: data[0][0].__setitem__(5, True),
    lambda data: data[0][0].__setitem__(5, 65),
    lambda data: data[0][0].__setitem__(3, 5),
    lambda data: data[0][0].__setitem__(0, 1),
    lambda data: data[0][0].__setitem__(4, 0),
    lambda data: data[0][0].__setitem__(2, "ask"),
    lambda data: data[0].append(data[0][0]),
    lambda data: data[0].append(["bell", "accept_bell", "bell", 0, 0, 1]),
    lambda data: data[0].append(["ask", "ask", "bell", 0, 0, 1]),
    lambda data: data.reverse(),
])
def test_no_text_extra_data_unbounded_credits_invalid_counts_or_order(change):
    records = examples()
    change(records)
    with pytest.raises(ValueError):
        fit.unpack(records, 3)


def test_distinguish_same_fallback_from_changing_the_selected_action():
    games = fit.unpack(examples()[:2], 3)
    model = fit.learn.Returns().fit(games)
    row = fit.stress(games, model)["by_situation"]["ask"]
    assert row["same"] == row["changed_to_action"] == 0
    assert row["fallback"] == 2
    other = deepcopy(games)
    other[0][0].pop()
    with pytest.raises(ValueError):
        fit.compare(fit.learn.Returns().fit(other), model)
