"""The speaking traveller needs an observed approach. Stale or bystander words do not count."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from actor_vigil import dialogue as d, pb
from actor_vigil.play import View
import vigil_practice as suite
import vigil_home_results as public
import vigil_where_check as trial


def example(event, **changes):
    trip = dict(arrived=True, start_px=201, caller_px=32, volunteer_px=22)
    return {**dict(event=event, voice="council" if event == "public" else "talk", seed=2632,
                   matched=event != "public", heard=4 if event == "public" else 2, replies=1,
                   response="no_stop" if event == "spawn" else "last_stop",
                   place={"spawn":"", "public":"shop", "mill":"mill"}[event], delay_s=2.1,
                   approach=event != "spawn", frames=0 if event == "spawn" else 4,
                   trip=trip if event == "mill" else None), **changes}


@pytest.mark.parametrize("event", ["spawn", "public", "mill"])
def test_release_contains_no_names_or_routes(event):
    name = "where-" + event
    cases = {name: list(suite.CASES[name])}
    row = suite.assess(name, example(event))
    public.verify({name: row}, cases)
    with pytest.raises(ValueError, match="public home"):
        public.verify({name: dict(row, near_frames=1)}, cases)
    assert suite.assess("where-" + event, example(event, message="user text", identity="name")) == dict(
        heard=4 if event == "public" else 2, replies=1, stop_confirmed=event != "spawn",
        near_frames=0 if event == "spawn" else 4, delay_s=2.1)


@pytest.mark.parametrize("event,edits", [
    ("public", dict(place="workshop")), ("public", dict(voice="aside")), ("public", dict(heard=2)),
    ("public", dict(matched=True)), ("public", dict(approach=False)), ("public", dict(frames=1)),
    ("public", dict(delay_s=float("nan"))), ("public", dict(replies=2)), ("public", dict(replies=True)),
    ("mill", dict(matched=False)), ("mill", dict(voice="council")), ("mill", dict(delay_s=7)),
    ("mill", dict(trip=None)), ("mill", dict(place="shop")), ("mill", dict(approach=False)),
    ("spawn", dict(place="shop")), ("spawn", dict(response="last_stop")), ("spawn", dict(frames=2)),
    ("spawn", dict(seed=2620)), ("spawn", dict(approach=True))])
def test_cannot_publish_an_unsubstantiated_whereabouts_answer(event, edits):
    with pytest.raises(ValueError):
        suite.assess("where-" + event, example(event, **edits))


def test_repeated_frame_or_unrelated_actor_cannot_prove_the_response():
    tracker = trial.Stops()
    def sample(n, x, phase="day", day=1):
        stamp = pb.Stamp(day=day, phase=phase, revision=n, round=1)
        w = pb.WatchObservation(position=dict(x=x, y=100), stamp=stamp, can_move=True)
        work = pb.WorkObservation(stamp=stamp, shop=dict(x=130, y=100))
        tracker.sample(View(n, w, work, pb.NearbyObservation(), pb.CouncilObservation()))

    sample(1, 130)
    sample(2, 130)
    assert not tracker.best
    sample(3, 10)
    sample(4, 95)
    sample(4, 99)
    sample(5, 108, phase="discussion")
    sample(6, 99)
    assert tracker.best["shop"] == 1
    sample(7, 100)
    sample(8, 112, day=2)
    assert tracker.best["shop"] == 2


def test_one_listener_clock_and_a_fresh_reply_to_the_right_person():
    text = "Где ты был?"
    note = d.Statement("last_stop", place="mill")
    words = d.phrase(note, {})
    def row(n, actor, target, age, value=words):
        return SimpleNamespace(number=n, day=1, person=actor, target=target, kind="talk", words=value, age=age)
    entries = [row(1, 2, 1, 5), row(2, 1, 2, 4, text), row(3, 3, 1, 3), row(4, 2, 1, 2.2)]
    w = SimpleNamespace(earshot=SimpleNamespace(recent=entries))
    args = (w, 1, text, d.vocabulary({}), {2}, "talk", 2)
    assert trial.reports(*args) == [(2, note, 1.8)]
    entries[3].target = 3
    with pytest.raises(RuntimeError):
        trial.reports(*args)
    entries.pop(1)
    assert trial.reports(*args) == []
