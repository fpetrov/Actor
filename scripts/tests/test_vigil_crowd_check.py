"""Checks for the short eight-player timing diagnostic."""
import json
from pathlib import Path
import sys

import pytest

from actor_vigil import dialogue as d, pb
sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_crowd_check as crowd


def fixture():
    guests = []
    for i in range(1, 9):
        w = pb.WatchObservation(stamp=dict(day=1, phase="day"))
        book = w.earshot
        book.self = i
        for ref in range(1, 9):
            book.participants.add(ref=ref, name="Тайна"+str(ref))
        age = 5.4 + i/10
        stream = book.recent
        stream.add(number=i, day=1, person=8, words="Есть идеи?", kind="talk", age=age)
        stream.add(number=i+1, day=1, person=1, target=8, kind="talk", age=age-.5,
                   words=d.SAYINGS["uncertain"][0])
        if i in (3, 4):
            stream.add(number=i+2, day=1, person=3, target=4, kind="aside", age=age-.8,
                       words=d.SAYINGS["invite_watch"][0])
        stream.add(number=i+len(stream), day=1, person=5, target=6, kind="whisper", age=age-1.2,
                   words=d.SAYINGS["invite_kit"][0])
        stream.add(number=i+len(stream), day=1, person=7, target=8, kind="talk", age=age-5.,
                   words=d.SAYINGS["invite_bell"][0])
        guests.append(w)
    return guests


def test_one_author_echo_counts_an_offer_and_only_a_local_listener_can_count_an_interruption():
    result = crowd.summary(fixture(), 8, 1, "Есть идеи?")
    assert result == dict(offers=2, offers_before_1_5s=2, close_offers=1, replies=1, from_first=1,
                          first_reply_s=.5, visitor_heard=2, visitor_close=0, listeners_with_close=1)
    assert not any(s in json.dumps(result, ensure_ascii=False) for s in ("Тайна", "идеи", "руны"))
    assert crowd.gaps([.9, .3]) == 0


@pytest.mark.parametrize("fault", [
    "duplicate", "missing", "time", "reverse", "outside", "private", "late", "ended", "gap", "roster", "nan",
])
def test_a_bad_anchor_or_a_leaked_aside_invalidates_the_whole_scene(fault):
    group = fixture()
    w = group[0]
    row = w.earshot.recent[0]
    match fault:
        case "duplicate": w.earshot.self = 2
        case "missing": row.words = "?"
        case "time": row.age = 4.99
        case "reverse": w.earshot.recent[1].age = 9
        case "outside": w.earshot.recent[2].person = 9
        case "private": w.earshot.recent[2].kind = "aside"
        case "late": row.age = 8.1
        case "ended": w.stamp.phase = "ended"
        case "gap": del w.earshot.recent[1]
        case "roster": del w.earshot.participants[-1]
        case "nan": w.earshot.recent[1].age = float("nan")
    with pytest.raises(ValueError):
        crowd.summary(group, 8, 1, "Есть идеи?")


def test_an_unheard_answer_does_not_count_even_when_its_author_spoke():
    group = fixture()
    del group[-1].earshot.recent[1]
    for r in group[-1].earshot.recent[1:]:
        r.number -= 1
    result = crowd.summary(group, 8, 1, "Есть идеи?")
    assert result["replies"] == result["from_first"] == 0
    assert result["first_reply_s"] is None
