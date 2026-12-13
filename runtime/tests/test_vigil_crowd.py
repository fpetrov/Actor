"""Timing probe for a stationary group. Test proposals, never infer delivery from them."""
import math

import pytest

from actor_vigil import strategy
from test_vigil_social import NAMES, inquiry, participant, scene, speak


STRIDES = (.10, .125, .15, .20, .25, .32, .40)
LINES = ("", "Лев, а ты что думаешь?", "Есть идеи?")


def square(me, n, seq, rows):
    names = {**NAMES, 5: "Лена", 6: "Олег", 7: "Фома", 8: "Оля"}
    refs = range(1, n + 1)
    v = scene(*rows, me=me, seq=seq, people=[participant(i, 100 + i) for i in refs if i != me])
    w = v.watch
    w.players = n
    del w.earshot.participants[:]
    for ref in refs:
        w.earshot.participants.add(ref=ref, name=names[ref])
    return v


def openings(n, line, stride):
    """Only ordinary speech is echoed after two observations.

    Keep private offers separate from their consequences, including
    counter-offers. The native exercise uses real movement and deliveries.
    """
    agents = [profile.open() for profile in strategy.varied(n-1)]
    rows = [(0, inquiry(line, person=n, kind="talk"))] if line else []
    offered = []
    for tick in range(math.ceil(5 / stride)):
        now = 80 + tick * stride
        for me, p in enumerate(agents, 1):
            p.clock = lambda: now
            heard = [dict(row, age=(tick-at)*stride) for at, row in rows if at <= tick]
            v = square(me, n, tick+1, heard)
            words = speak(p, v, now)
            if not line:
                assert not p.frame.facts.get("awaiting_reply")
            if words:
                choice = p.initiative.log[-1]
                offered.append((tick*stride, me, choice["topic"], words["target"], choice["reply"]))
                if words["voice"] == "talk":
                    rows.append((tick+2, inquiry(words["text"], person=me, kind="talk", target=words["target"])))
    return offered


@pytest.mark.parametrize("stride", STRIDES)
@pytest.mark.parametrize("n", [6, 8])
@pytest.mark.parametrize("line", LINES)
def test_neighbourhood_staggers_new_asks_without_delaying_the_answer(n, line, stride):
    offered = openings(n, line, stride)
    assert len(offered) == n // 2
    assert all(b[0] - a[0] >= .6 - 1e-6 for a, b in zip(offered, offered[1:]))
    assert [entry[1:] for entry in offered if entry[-1]] == ([(1, "street_reply", n, 1)] if line else [])
    if line:
        assert offered[0][0] < .85 and offered[0][-1]
    assert all(peer == me + 1 and topic == "introduction" for _, me, topic, peer, reply in offered if not reply)


def test_no_delayed_invitation_to_someone_who_already_left():
    p = strategy.varied(7)[-1].open()
    for seq in range(1, 17):
        v = square(7, 8, seq, [])
        if seq > 4:
            del v.nearby.people[-1]
        now = 80 + seq/4
        p.clock = lambda: now
        assert not speak(p, v, now)
        assert not p.frame.facts.get("awaiting_reply")
    assert not p.initiative.log
