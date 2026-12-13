"""The caller can hear two groups even when they cannot hear each other.

Stationary counterfactual on an unobstructed line. Reuse the real listeners,
topic selection and cooldowns. No navigation, walls or simulated purchases.
"""
from pathlib import Path
import sys

import pytest

from actor_vigil import dialogue, jobs, neighbours, strategy
sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_group_turns as group


WALK = "Давайте вместе ходить"
SPLIT = (-90, 92, 108, 0)
CROWDED = (-90, 92, 108, -123, 128, 115, -106, 0)


def exchange(positions, prompt=WALK, *, voice="talk", target=0, delay=1, poor=()):
    caller = len(positions)
    names = {i: group.NAMES[i-1] for i in range(1, caller+1)}
    lexicon = dialogue.vocabulary(names)
    agents = [p.open() for p in strategy.varied(caller-1)]

    def within(kind, a, b):
        return abs(positions[a-1] - positions[b-1]) <= neighbours.VOICE_RANGE[kind]

    def receives(me, row):
        if row["kind"] == "aside" and me not in (row["person"], row["target"]):
            return False
        return within(row["kind"], me, row["person"])

    question = dict(kind=voice, person=caller, words=prompt, target=target)
    timeline = [(0, question)]
    replies = []
    for tick in range(36):
        for me, agent in enumerate(agents, 1):
            heard = [(at, r) for at, r in timeline if at <= tick and receives(me, r)]
            view = group.scene(caller, "poor" if me in poor else "walk", me, tick, heard, names,
                               client_timing=True)
            view.watch.position.x = 1000 + positions[me-1]
            for peer in view.nearby.people:
                peer.at.x = 1000 + positions[peer.ref-1]
                modes = [v for v in peer.addressable if within(v, me, peer.ref)]
                del peer.addressable[:]
                peer.addressable.extend(modes)
            agent.clock = lambda: 20. + tick / 5
            frame = agent.observe(jobs.from_view(view, str(me), "split"), view)
            line = agent.initiative.voice(frame, view, agent.clock())
            if not line:
                continue
            row = dict(person=me, words=line["text"], target=line.get("target", 0), kind=line["voice"])
            assert not row["target"] or within(row["kind"], me, row["target"])
            timeline.append((tick + delay, row))
            # Receipt numbers are personal. Receipt 1 need not be the caller's line.
            if not heard or heard[0][1] is not question or agent.initiative.log[-1]["reply"] != 1:
                continue
            assert (row["target"], row["kind"]) == (caller, voice)
            replies.append((me, dialogue.interpret(row["words"], lexicon).intent, tick))
    return replies


@pytest.mark.parametrize("positions", [SPLIT, CROWDED])
@pytest.mark.parametrize("prompt,response", [(WALK, "along"), ("Что думаете?", "uncertain"),
                                              ("Купите бинт", "accept_kit")])
@pytest.mark.parametrize("delay", [1, 2])
def test_independent_replies_do_not_require_a_global_speaker_lock(positions, prompt, response, delay):
    apart = exchange(positions, prompt, delay=delay)
    together = exchange(tuple(x // 2 for x in positions), prompt, delay=delay)
    assert [(i, r) for i, r, _ in apart] == [(1, response), (2, response)]
    assert together == apart[:1]
    assert apart[1][2] > apart[0][2]


@pytest.mark.parametrize("positions", [SPLIT, CROWDED])
def test_direct_or_named_request_even_when_the_neighbours_cannot_hear_the_reply(positions):
    for replies in (exchange(positions, "Настя, давайте вместе ходить"), exchange(positions, target=2)):
        assert [(i, r) for i, r, _ in replies] == [(2, "along")]


def test_the_other_groups_purse_does_not_change_our_reply_or_its_timing():
    rich = exchange(SPLIT, "Купите бинт")
    poor = exchange(SPLIT, "Купите бинт", poor=(1,))
    assert [(i, r) for i, r, _ in poor] == [(2, "accept_kit"), (1, "decline")]
    assert poor[0] == rich[1]


@pytest.mark.parametrize("voice,radius", [("whisper", 48), ("talk", 144)])
def test_only_the_two_inside_the_range_can_answer(voice, radius):
    replies = exchange((-radius, radius, radius+1, 0), voice=voice)
    assert [(i, r) for i, r, _ in replies] == [(1, "along"), (2, "along")]
    assert exchange((-radius-1, radius+1, radius+19, 0), voice=voice) == []


def test_at_the_same_positions_the_voice_changes_who_hears_a_reply():
    positions = (-32, 40, 87, 0)
    assert [i for i, _, _ in exchange(positions)] == [1]
    assert [i for i, _, _ in exchange(positions, voice="whisper")] == [1, 2]
    assert [i for i, _, _ in exchange((-12, 17, 22, 0), voice="aside", target=2)] == [2]
