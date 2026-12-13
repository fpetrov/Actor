"""A bystander can give a volunteer the first chance to ring, using two local receipts."""
import pytest

from actor_vigil import pb, social, strategy
from actor_vigil.handbook import handbook
from test_vigil_neighbours import ask
from test_vigil_social import KIT, participant, said, scene, update


def at_bell(*rows, clock=.623, **kwargs):
    v = scene(*rows, start=clock, bell_open=True, **kwargs)
    v.work.belfry.CopyFrom(v.watch.position)
    v.watch.available.append(pb.ACTION_KIND_RING)
    return v


def choices(observer, view):
    frame = update(observer, view)
    return frame, {g.name for g in social.Company(convene=True)(frame).goals}


def heard(mode="talk", age=54):
    return (ask("Можете созвать сход?", who=4, mode=mode, age=age),
            said(2, "accept_bell", target=4, mode=mode, age=age - .7))


@pytest.mark.parametrize("mode", ["talk", "whisper"])
@pytest.mark.parametrize("who", [1, 2, 3])
def test_only_the_responder_rings_first_if_everyone_heard_the_group_agreement(mode, who):
    observer = strategy.varied(3)[who - 1].open()
    observer.clock = lambda: 80.
    question, reply = heard(mode)
    initial, jobs = choices(observer, at_bell(question, reply, me=who))
    assert ("convene" in jobs) == (who == 2)
    if who == 2:
        assert observer.book.assignment == "bell"
    else:
        assert not observer.book.assignment and not observer.book.allies
        assert observer.book.trust(2) >= .52
        # When a backup is needed the exchange may already be off the screen.
        late, jobs = choices(observer, at_bell(me=who, clock=handbook().bellStart + .02, seq=2))
        assert "convene" in jobs and social.wake(initial) != social.wake(late)


def test_one_missing_turn_or_an_unrelated_arrangement_cannot_silence_a_neighbour():
    offer, echo = heard()
    for rows in ((), (offer,), (echo,), (echo, offer), (offer, {**echo, "target": 3}),
                 (offer, {**echo, "kind": "whisper"}), (offer, {**echo, "age": 46}),
                 (offer, {**echo, "age": 55}), (offer, said(2, "accept_kit", target=4)),
                 (ask("Купите бинт", who=4, age=54), echo),
                 (ask("Лев, можете созвать сход?", who=4, age=54), echo),
                 (offer, echo, said(2, "", mode="sight_change"))):
        _, goals = choices(strategy.varied(3)[0].open(), at_bell(*rows))
        assert "convene" in goals


def test_only_the_listener_yields_and_only_until_the_next_day():
    offer, reply = heard()
    a, b = [strategy.varied(3)[0].open() for _ in range(2)]
    update(a, scene(offer, start=.31))
    _, jobs = choices(a, at_bell(offer, reply, seq=2))
    assert "convene" not in jobs
    assert "convene" in choices(b, at_bell(reply))[1]
    assert "convene" in choices(a, at_bell(day=2, seq=3))[1]


def test_an_overheard_offer_leaves_urgent_help_available():
    observer = strategy.varied(3)[0].open()
    _, goals = choices(observer, at_bell(*heard(), inventory=[KIT], people=[participant(3, wounded=True)]))
    assert "convene" not in goals
    assert "rescue" in goals


def test_a_volunteer_keeps_their_own_echo_even_if_two_acceptances_cross():
    # Someone else's line may already be on its way when the player speaks.
    offer, answer = heard()
    observer = strategy.varied(3)[0].open()
    local = said(1, "accept_bell", target=4, age=53.1)
    _, goals = choices(observer, at_bell(offer, answer, local))
    assert observer.book.assignment == "bell" and "convene" in goals


def test_a_later_sighting_or_lack_of_trust_revokes_the_short_wait():
    offer, answer = heard()
    observer = strategy.varied(3)[0].open()
    assert "convene" not in choices(observer, at_bell(offer, answer))[1]
    assert "convene" in choices(observer, at_bell(offer, answer, said(2, "", mode="sight_change"), seq=2))[1]
    recent = strategy.varied(3)[1].open()
    _, goals = choices(recent, at_bell(offer, answer, said(3, "accuse", 2)))
    assert recent.book.trust(2) < .52 and "convene" in goals


def test_an_overheard_answer_does_not_stop_the_approach_to_the_square():
    observer = strategy.varied(3)[0].open()
    frame, goals = choices(observer, scene(*heard(), start=.59))
    assert not frame.facts.get("defer_ring") and "assemble" in goals
