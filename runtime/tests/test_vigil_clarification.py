import json

import pytest

from actor_vigil import clarification as turns, social
from actor_vigil.dialogue import Statement, interpret, vocabulary
from test_vigil_social import NAMES, participant, said, scene, update

OTHER = "Could I count on you for the bandages?"


def visitor(**kwargs):
    return social.Perspective(clock=lambda: 20., **kwargs)


def row(author, line, age=0.):
    return dict(person=author, target=line["target"], kind=line["voice"], words=line["text"], age=age)


def emit(p, view):
    frame = update(p, view)
    return p.initiative.voice(frame, view, p.clock())


def intro():
    p = visitor(clarify="pause", wording=lambda intent, i: OTHER)
    first = emit(p, scene(people=[participant(2)]))
    assert first == dict(voice="aside", target=2, text=OTHER)
    assert not p.book.sent and not p.book.offers
    return p, row(1, first)


def test_each_simple_restatement_keeps_its_original_non_evidential_intent():
    lexicon = vocabulary(NAMES)
    for label, variants in turns.SIMPLE.items():
        for text in variants:
            assert interpret(text, lexicon) == Statement(label)
            assert not interpret(text, lexicon).concern


def test_two_independent_owners_complete_the_exchange_after_a_real_echo_and_cooldown():
    p, invite = intro()
    q = visitor(clarify="pause")
    left, right = dict(me=1, people=[participant(2)]), dict(me=2, people=[participant(1)])
    request = emit(q, scene(invite, **right))
    assert q.book.turns[-1].intent == "unknown" and not q.book.offers
    assert request == dict(voice="aside", target=1, text="Could you put that another way?")
    repeat = row(2, request)
    assert not q.book.assignment
    f = update(q, scene(invite, repeat, seq=2, **right))
    assert social.Company()(f).wait_reason == "conversation"
    p.clock = q.clock = lambda: 22.6
    simplified = emit(p, scene(invite, repeat, seq=2, **left))
    assert p.book.turns[0].intent == "invite_kit" and p.book.turns[0].issued
    assert simplified == dict(voice="aside", target=2, text="Can you bring a bandage?")
    assert q.book.turns[0].intent == "unknown"
    again = row(1, simplified)
    accepted = emit(q, scene(invite, repeat, again, seq=3, **right))
    assert interpret(accepted["text"], q.book.lexicon).intent == "accept_kit"
    assert q.frame.facts["awaiting_reply"]
    assert not q.book.assignment and not q.book.allies
    history = (invite, repeat, again, row(2, accepted))
    update(p, scene(*history, seq=3, **left))
    f = update(q, scene(*history, seq=4, **right))
    assert not f.facts["awaiting_reply"] and {g.name for g in social.Company()(f).goals} >= {"pledged_kit"}
    assert q.book.assignment == "kit" and q.book.allies == {1} and p.book.allies == {2}
    assert p.book.turns[2].restated and not q.book.turns[2].issued
    for perspective in (p, q):
        assert OTHER not in json.dumps(list(perspective.book.events), ensure_ascii=False)
        assert not perspective.book.direct and not perspective.book.suspect()


@pytest.mark.parametrize("variant", ["no_echo", "other_words", "other_name", "no_range", "late", "overheard",
                                      "reply_since", "new_day", "interrupted", "dead", "same_again"])
def test_repeat_cannot_elicit_an_unconfirmed_stale_or_someone_elses_question(variant):
    p, invite = intro()
    rows = [invite, said(2, "repeat", target=1)]
    contacts = [participant(2), participant(3)]
    p.clock = lambda: 21.
    kwargs = {}
    if variant == "no_echo":
        rows.pop(0)
    elif variant == "other_words":
        rows[0] = {**invite, "words": "Кто-нибудь видел мельницу?"}
    elif variant == "other_name":
        rows[1]["person"] = 3
    elif variant == "no_range":
        contacts[0]["addressable"] = ["talk", "whisper"]
    elif variant == "late":
        rows[0]["age"] = 12
    elif variant == "overheard":
        rows[1]["target"] = 3
    elif variant == "reply_since":
        rows.insert(1, said(2, "nothing", target=1))
    elif variant == "new_day":
        kwargs["day"] = 2
    elif variant == "interrupted":
        rows.append(said(2, "accept_kit", target=1))
    elif variant == "dead":
        kwargs["out"] = True
    else:
        reply = emit(p, scene(*rows, seq=2, people=contacts))
        assert reply["voice"] == "aside"
        rows.extend([row(1, reply), said(2, "repeat", target=1)])
        p.clock = lambda: 24.
    attempt = emit(p, scene(*rows, people=contacts, seq=3, **kwargs))
    assert attempt is None


@pytest.mark.parametrize("mode", ("off", "passing", "pause"))
def test_unaddressed_ignored_and_no_follow_up_on_a_quote_or_broadcast(mode):
    for text, channel, target in ((OTHER, "talk", 0), (OTHER, "whisper", 3), (OTHER, "call", 2),
                                 ("Слышал", "talk", 2), ("Он сказал «беги»?", "aside", 2),
                                 ("Иди? Куда?", "talk", 2), ("Ян <b>?", "talk", 2)):
        p = visitor(clarify=mode)
        message = dict(person=1, words=text, target=target, kind=channel)
        assert emit(p, scene(message, me=2, people=[participant(1)])) is None


def test_repeat_has_a_timeout_stays_private_and_yields_to_wounds_and_alarm():
    p = visitor(clarify="pause")
    invite = dict(person=1, words=OTHER, target=2, kind="aside")
    params = dict(me=2, people=[participant(1)])
    assert not emit(visitor(clarify="off"), scene(invite, **params))
    attempt = emit(p, scene(invite, **params))
    repeat = row(2, attempt)
    assert update(p, scene(invite, repeat, seq=2, **params)).facts["awaiting_reply"]
    assert not update(p, scene(invite, repeat, seq=3, me=2)).facts["awaiting_reply"]
    assert not update(p, scene(invite, repeat, seq=4, wounded=True, **params)).facts.get("awaiting_reply")
    assert not update(p, scene(invite, repeat, said(3, "danger"), seq=5, **params)).facts.get("awaiting_reply")
    p.clock = lambda: 26.
    assert emit(p, scene(invite, repeat, invite, seq=6, **params)) is None
    assert not p.frame.facts.get("awaiting_reply")


def test_only_ask_for_repetition_once_and_do_not_accept_new_sight_or_roster_information():
    with pytest.raises(ValueError):
        visitor(clarify="discover")
    p = visitor()
    params = dict(me=2, people=[participant(1)])
    claim = said(1, "report", 3, target=2, mode="aside")
    assert emit(p, scene(claim, **params)) is None
    assert p.book.witnesses(3) == {1} and not p.book.direct
    p.clock = lambda: 23.
    assert emit(p, scene(claim, said(1, "repeat", target=2), seq=2, **params)) is None


def test_cooldown_removes_addressable_modes_but_does_not_prove_the_peer_has_left():
    p, invite = intro()
    repeat = said(2, "repeat", target=1, mode="aside")
    for seq, x, cooldown, expected in ((2, 116, 2., True), (3, 127, 1., False), (4, 115, 0., False)):
        v = scene(invite, repeat, seq=seq, voices=(), people=[participant(2, x=x, addressable=())])
        v.watch.earshot.cooldown = cooldown
        assert emit(p, v) is None
        assert p.frame.facts["awaiting_reply"] is expected
    p.clock = lambda: 22.6
    answer = emit(p, scene(invite, repeat, seq=5, people=[participant(2, x=116)]))
    assert answer and answer["voice"] == "aside" and answer["target"] == 2


@pytest.mark.parametrize("clarify,asks,waits", [("pause", True, True), ("passing", True, False), ("off", False, False)])
def test_profile_applies_to_real_listening_and_gives_way_to_danger(clarify, asks, waits):
    from actor_vigil import strategy

    _, invite = intro()
    q = strategy.build(mode="rules", clarify=clarify).open()
    q.clock = lambda: 20.
    params = dict(me=2, people=[participant(1)])
    request = emit(q, scene(invite, **params))
    assert bool(request and request["text"] == "Could you put that another way?") is asks
    if not asks:
        assert not q.book.assignment
        return
    repeat = row(2, request)
    ready = update(q, scene(invite, repeat, seq=2, **params))
    assert (social.Company()(ready).wait_reason == "conversation") is waits
    for event in (scene(invite, repeat, said(3, "danger"), seq=3, **params),
                  scene(invite, repeat, seq=4, wounded=True, **params)):
        assert social.Company()(update(q, event)).wait_reason != "conversation"


def test_reused_listener_frame_expires_once_without_recounting_turns():
    import time
    from types import SimpleNamespace

    _, invite = intro()
    q = visitor(clarify="pause")
    params = dict(me=2, people=[participant(1)])
    repeat = row(2, emit(q, scene(invite, **params)))
    view = scene(invite, repeat, seq=2, **params)
    original = update(q, view)
    receipts = tuple(q.book.turns)
    projected = q.profile["projection_count"]
    entry = SimpleNamespace(payload=view.watch, sequence=2, received_at=time.monotonic())
    session = SimpleNamespace(world=SimpleNamespace(self_actor_id=original.owner,
                              latest_entry=lambda *a, **kw: entry), closed=SimpleNamespace(is_set=lambda: False))
    q.clock = lambda: 23.39
    assert q(session) is original and original.facts["awaiting_reply"]
    q.clock = lambda: 23.41
    expired = q(session)
    assert expired is not original and not expired.facts["awaiting_reply"]
    assert original.facts["awaiting_reply"] and social.wake(original) != social.wake(expired)
    assert q(session) is expired
    assert not update(q, view).facts["awaiting_reply"]
    assert tuple(q.book.turns) == receipts and q.profile["projection_count"] == projected
