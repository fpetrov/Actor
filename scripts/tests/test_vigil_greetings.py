"""Late first frames and the audience's independent opportunity to answer."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_greeting_check as check


@pytest.mark.parametrize("case", check.PROMPTS)
@pytest.mark.parametrize("seats", [4, 8])
def test_a_specific_addressee_retains_their_turn_and_stale_words_expire(case, seats):
    assert check.listen(seats, "everyone", 9, 2, case, target=seats - 1) == [[9, seats - 1]]
    assert check.listen(seats, "everyone", 31, 1, case) == []
    assert check.listen(seats, "everyone", 31, 2, case, target=1) == []


@pytest.mark.parametrize("pause", check.PAUSES)
def test_no_interruption_produces_the_same_single_response(pause):
    assert check.listen(4, pause, 0, 1) == [[2, 1]]


@pytest.mark.parametrize("bad", [dict(seats=2), dict(gap=-1), dict(gap=True), dict(delivery=0),
                                 dict(target=4), dict(pause="never"), dict(case="extra")])
def test_only_fixed_probe_inputs(bad):
    with pytest.raises(ValueError):
        check.listen(**{**dict(seats=4, pause="first", gap=1, delivery=1), **bad})


def examples():
    plan = check.plan("hello")
    return plan, {key: [[] for _ in plan["gap_ticks"]] for key, *_ in check.scenarios(plan)}


def test_count_the_whole_schedule_including_a_burst_or_silence():
    plan, rows = examples()
    rows["8-2-everyone"][6] = [[6, 1], [6, 2]]
    rows["4-1-first"][13] = [[7, 2]]
    assert check.totals(plan, rows) == dict(silent=370, multiple=1, single=1)


@pytest.mark.parametrize("row", [[[2, 1]], [[6, 1], [7, 1]], [[7, 2], [6, 1]], [[6, 4]], [[6, True]],
                                 [[31, 3]], [[6, 1, "extra"]], [[6]], "bad", {}, None])
def test_no_impossible_time_extra_field_or_duplicate_speaker(row):
    plan, rows = examples()
    rows["4-2-everyone"][6] = row
    with pytest.raises(ValueError):
        check.totals(plan, rows)


def test_cannot_drop_a_case_or_a_whole_schedule():
    plan, rows = examples()
    rows["4-2-everyone"].pop()
    with pytest.raises(ValueError):
        check.totals(plan, rows)
    del rows["4-2-everyone"]
    with pytest.raises(ValueError):
        check.totals(plan, rows)
