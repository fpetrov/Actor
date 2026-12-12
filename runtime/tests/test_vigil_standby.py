import pytest

from actor_research import standby
from test_vigil_partners import arranged, daytime
from test_vigil_social import KIT, scene, update


def players():
    p, observe = arranged("standby"), standby.Observer()
    def see(v):
        observe(update(p, v), v)
    see(daytime())
    see(daytime(seq=2, start=.61, stock=3))
    ringing = scene(me=3, phase="ringing", seq=3, start=.63, inventory=[KIT], selected=1)
    ringing.council.self = 6
    ringing.watch.position.CopyFrom(ringing.work.belfry)
    see(ringing)
    see(scene(me=3, phase="night", seq=4, start=.82, inventory=[KIT], selected=1))
    see(scene(me=3, phase="night", seq=5, start=.84, selected=0))
    see(scene(me=3, phase="day", day=2, seq=6))
    return [dict(ref=3, events=list(p.book.events), bell_window=observe.rows,
                 councils=[dict(day=1, revision=3, own=False)],
                 actions=[dict(goal="standby", day=1, phase="day", revision=2, ok=True),
                          dict(goal="rescue", day=1, phase="night", revision=6,
                               ok=True, end_day=1, end_clock=.925, end_phase="night")]),
            dict(ref=2, events=[], bell_window={}, councils=[], actions=[])]


def test_only_the_first_frame_is_retained_per_checkpoint():
    p = players()
    assert p[0]["bell_window"] == {
        "delegate": dict(revision=1, clock=pytest.approx(.58), stock=2, hand="kit", sponsor=3, volunteer=2),
        "ring": dict(revision=3, clock=pytest.approx(.63), stock=1, hand="kit", near=True),
        "night": dict(revision=4, clock=pytest.approx(.82), stock=1, hand="kit"),
    }
    counts = standby.counts(p, 2)
    assert set(counts) == set(standby.METRICS)
    assert {k for k, v in counts.items() if v == 0} == {"free_hand", "backup_selected"}
    assert max(counts.values()) == 1


@pytest.mark.parametrize("change,expected", [
    (dict(end_clock=.930), (1, 1)), (dict(end_clock=.934), (1, 0)), (dict(end_clock=.01), (1, 0)),
    (dict(end_day=2), (0, 0)), (dict(end_phase="ended"), (0, 0)), (dict(ok=False), (0, 0)),
])
def test_only_confirmed_completions_within_twenty_simulated_seconds_of_the_first_verdict(change, expected):
    p = players()
    p[0]["actions"][-1].update(change)
    counts = standby.counts(p, 2)
    assert (counts["after_council_aid"], counts["early_aid"]) == expected


@pytest.mark.parametrize("corrupt", [
    lambda p: p[1].pop("bell_window"),
    lambda p: p[0]["events"].pop(0),
    lambda p: p[0]["events"][1].update(revision=9),
    lambda p: p[0]["bell_window"]["night"].update(stock=0),
    lambda p: p[0]["bell_window"]["delegate"].update(volunteer=3),
    lambda p: p[0]["bell_window"]["ring"].update(revision=2),
    lambda p: p[0]["actions"][-1].update(end_clock=float("nan")),
    lambda p: p[0]["councils"].clear(),
    lambda p: p[1].update(bell_window=p[0]["bell_window"]),
])
def test_corrupted_or_cross_owner_rows_fail_closed(corrupt):
    p = players()
    corrupt(p)
    with pytest.raises(ValueError):
        standby.counts(p, 2)
