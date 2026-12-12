from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vigil_deliberation as d


def samples():
    return [dict(turn=t, delay=wait, parallel=side, lines=n+2, frames=621, gap_ms=120.,
                 restarts=1, restart_ms=wait, decisions=10 if side else 10+n, attempts=1,
                 confirmed=1, sent=1, defence_ms=[60.], ballot=0, vote_ms=wait+10.)
            for t in (0, 1) for n in d.DENSITIES for wait, side in d.CASES]


def test_same_person_accused_after_the_same_opening_in_every_condition():
    for n in d.DENSITIES:
        lines = d.schedule(n)
        assert len(lines) == n+2 and lines[0][0] == 0 and lines[-1][0] == 55
        assert all(a[0] < b[0] for a, b in zip(lines, lines[1:]))
        notes = [d.dialogue.interpret(words, d.LEXICON) for _, _, words in lines]
        assert notes[0].intent == "ask" and notes[-1] == d.dialogue.Statement("accuse", 1)
        assert all(note.intent == "unknown" for note in notes[1:-1])


@pytest.mark.parametrize("changed", [dict(ballot=2), dict(defence_ms=[5000]), dict(vote_ms=18000),
                                      dict(confirmed=0), dict(decisions=46), dict(attempts=2)])
def test_require_a_single_confirmed_answer_and_no_loss_in_any_crowded_pair(changed):
    rows = samples()
    assert d.evaluate(rows)["eligible"]
    assert d.evaluate(rows[::-1]) == d.evaluate(rows)
    rows[-1].update(changed)
    assert not d.evaluate(rows)["eligible"]


@pytest.mark.parametrize("bad", [dict(ballot=1), dict(gap_ms=1000), dict(confirmed=2),
                                 dict(vote_ms=None), dict(parallel=1), dict(delay=120),
                                 dict(defence_ms=[float("nan")]), dict(raw_dialogue="private")])
def test_reject_stale_or_impossible_receipts(bad):
    rows = samples()
    rows[-1].update(bad)
    with pytest.raises(ValueError):
        d.evaluate(rows)
    with pytest.raises(ValueError):
        d.evaluate(rows[:-1])
    with pytest.raises(ValueError):
        d.evaluate([*rows[:-1], rows[0]])


@pytest.mark.asyncio
async def test_burst_evicts_old_lines_only_from_the_current_roster():
    a, b = d.Meeting(36), d.Meeting(0)
    try:
        for m in (a, b):
            await m.hello()
            m.publish(0, 2, d.QUESTION)
            await m.snapshot(0, "discussion")
        for x in a.script[1:]:
            a.publish(*x)
        await a.snapshot(55, "discussion")
        assert a.owner.world.events[-1].payload.reason == "heard"
        view = a.owner.world.latest(d.pb.WatchObservation, capability_id=d.WATCH)
        assert view.phase_duration_seconds == 60 and view.phase_seconds_left == 5
        assert len(view.earshot.recent) == 24 and view.earshot.recent[-1].words == d.CHARGE
        assert len(b.owner.world.latest(d.pb.WatchObservation, capability_id=d.WATCH).earshot.recent) == 1
    finally:
        a.owner.close()
        b.owner.close()
