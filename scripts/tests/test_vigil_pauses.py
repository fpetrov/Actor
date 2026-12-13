"""Retrospective analysis must keep public decision times and main arms separate."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_pauses as p


def cell(n=2):
    return dict(clock_lines=n, early_lines=n, middle_lines=0, final_lines=0,
                late_endorsements=0, late_speakers=0)


def players():
    return [dict(ref=100 + seat, council_clock=60, verdict={"ballot": 1}, speech=[], events=[],
                 private="DO_NOT_PUBLISH") for seat in range(1, 5)]


def turn(**changes):
    line = dict(reply=0, subject=102, choice="report", day=1, phase="discussion", discussion_ms=10000,
                duration_ms=60000, status="succeeded", target=0, voice="council", revision=2,
                words="DO_NOT_PUBLISH")
    return {**line, **changes}


def collect(group):
    return p.collect(2700, "formal", group, {"seeds": [2700], "discussion_seconds": 60})


def test_extract_decisions_excludes_content_handles_and_failed_attempts():
    group = players()
    group[2]["speech"] = [turn(), turn(day=2)]
    group[1]["speech"] = [turn(choice="deny", subject=0, discussion_ms=12000, reply=5)]
    group[1]["events"] = [dict(number=5, day=1, revision=1, voice="council", phase="discussion", source=103)]
    group[0]["speech"] = [turn(status="cancelled")]
    assert collect(group) == [[10000, 3, "report", 2], [12000, 2, "deny", 0]]
    group[1]["events"].clear()
    with pytest.raises(ValueError, match="reference"):
        collect(group)


@pytest.mark.parametrize("change", [dict(subject=200), dict(target=100), dict(subject=True), dict(target=False)])
def test_extract_does_not_export_private_or_unresolved_addresses(change):
    group = players()
    group[0]["speech"] = [turn(**change)]
    with pytest.raises(ValueError):
        collect(group)


R = [10000, 3, "report", 2]
D = [11000, 2, "deny", 0]
A = [12000, 4, "defend", 2]


@pytest.mark.parametrize("block", [
    [[1, 1, "accuse", 1]], [[1, 0, "report", 1]], [[1, 5, "deny", 0]],
    [[1, 2, "whisper", 1]], [[True, 2, "ask", 0]], [[1, 2, "ask", False]], [[1, 2, "deny", 3]],
    [R, R], [D, R], [A[:-1]], [[i, 2, "ask", 0] for i in range(5)]])
def test_invalid_history_cannot_replay(block):
    with pytest.raises(ValueError):
        p.restore(block, cell(len(block)))


def test_link_to_published_clock_checks_each_bin_and_actor_count():
    late = [[23000, 1, "accuse", 2], [48000, 1, "accuse", 3]]
    bound = dict(clock_lines=2, early_lines=0, middle_lines=1, final_lines=1,
                 late_endorsements=2, late_speakers=1)
    assert len(p.restore(late, bound)) == 2
    for key in bound:
        with pytest.raises(ValueError):
            p.restore(late, {**bound, key: bound[key] + 1})


@pytest.mark.parametrize("block,second,expect", [
    ([], 30, "empty"), ([R], 30, "no_question"), ([D], 30, "no_question"),
    ([R, D], 20.49, "recent"), ([R, D], 20.5, "denial"), ([R, D, [22000, *A[1:]]], 21, "denial"),
    ([R, D, A], 30, "defence"), ([[9000, 3, "accuse", 2]], 30, "why")])
def test_use_only_the_history_available_at_each_instant(block, second, expect):
    assert p.opportunity(p.restore(block, cell(len(block))), second) == expect


def test_same_timestamp_cannot_establish_prior_accusation():
    tied = [[10000, 2, "deny", 0], R]
    assert p.alternatives(p.restore(tied, cell()), 30) == ({"denial", "no_question"}, True)
    assert p.alternatives(p.restore([R, D], cell()), 30) == ({"denial"}, False)
    assert p.alternatives(p.restore(tied, cell()), 7) == ({"empty"}, False)


def test_the_repeat_is_not_a_new_independent_main_start():
    plan = SimpleNamespace(seeds=p.SEEDS, reference="formal", seats=4, arms=p.ARMS)
    blocks = {arm: {str(s): [] if arm == "repeat" else [R, D] for s in p.SEEDS} for arm in p.ARMS}
    cells = {a: {k: cell(len(lines)) for k, lines in rooms.items()} for a, rooms in blocks.items()}
    totals = {a: {"counts": {"clock_lines": sum(map(len, rows.values()))}} for a, rows in blocks.items()}
    result = p.calculate("verdict-minute", plan, blocks, cells, totals)
    assert result["main"]["30"]["either"] == result["main"]["30"]["rooms"] == 64
    assert result["arms"]["repeat"]["30"]["empty"] == 16
    totals["repeat"]["counts"]["clock_lines"] = 1
    with pytest.raises(ValueError):
        p.calculate("verdict-minute", plan, blocks, cells, totals)
    del blocks["repeat"]["2700"]
    with pytest.raises(ValueError):
        p.calculate("verdict-minute", plan, blocks, cells, totals)
