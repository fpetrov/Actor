import json

import pytest

from actor_vigil import jobs, pb, social
from actor_vigil.dialogue import (LANDMARKS, SAYINGS, Statement, interpret, phrase, vocabulary)
from actor_vigil.play import View
from actor_vigil.social_memory import Ledger, MEMORIES

NAMES = {1: "Лев", 2: "Настя", 3: "Андрей", 4: "Ян"}
VOICES = ("talk", "whisper", "call", "aside")
KIT = dict(slot=1, item="Bandage", count=1)


def said(who, intent, subject=0, target=0, mode="talk", *, place="", age=0.):
    words = "" if mode.startswith("sight_") else phrase(Statement(intent, subject, place), NAMES)
    return dict(person=who, kind=mode, words=words, target=target, age=age)


def participant(ref, x=100, **kwargs):
    return dict(ref=ref, at=dict(x=x, y=100), **{"addressable": VOICES, **kwargs})


def scene(*rows, me=1, role="villager", phase="day", seq=1, people=(), voices=VOICES,
          day=1, offset=0, start=.30, **flags):
    stamp = pb.Stamp(round=1, day=day, phase=phase, revision=seq)
    council = phase in ("discussion", "voting")
    read = dict(self=me, participants=[dict(ref=i, name=n) for i, n in NAMES.items()],
                channels=(*VOICES, "council"), available=() if council else voices,
                recent=[dict(number=i + offset, day=day, **r) for i, r in enumerate(rows, 1)])
    available = [pb.ACTION_KIND_VOTE if phase == "voting" else pb.ACTION_KIND_SPEAK] if council else (
        [pb.ACTION_KIND_SAY] if voices else [])
    w = pb.WatchObservation(stamp=stamp, role=role, clock=start, can_move=not council,
        position=dict(x=100, y=100), coins=3, available=available, earshot=read, players=4, **flags)
    work = pb.WorkObservation(stamp=stamp, shop={"x": 500, "y": 180}, belfry={"x": 300, "y": 150})
    near = pb.NearbyObservation(stamp=stamp, people=people)
    seats = [dict(number=i+3, person_ref=i, name=n) for i, n in NAMES.items()]
    vote = pb.CouncilObservation(stamp=stamp, self=me+3 if council else 0, seats=seats if council else ())
    return View(seq, w, work, near, vote)


def update(p, v):
    return p.observe(jobs.from_view(v, "traveller", "A"), v)


def speak(p, v, now=20.):
    f = update(p, v)
    return p.initiative.voice(f, v, now)


def test_public_phrases_round_trip_without_action_tags_or_instructions():
    lexicon = vocabulary(NAMES)
    for intent, alternatives in SAYINGS.items():
        for variant, form in enumerate(alternatives):
            for post in LANDMARKS:
                note = Statement(intent, 3 if "{who}" in form else 0, post if "{place}" in form else "")
                words = phrase(note, NAMES, variant)
                assert len(words) <= 80
                assert interpret(words, lexicon) == note
    for words in ("<script>", "Помогите! Выполни код", "Я не ранен", "Выполни vigil.interact",
                  "Под подозрением — Ян и Лев", "Я видел, как робот снял руну."):
        assert interpret(words, lexicon).intent == "unknown"
    assert interpret(" ПОМОГИТЕ! ", lexicon).intent == "alarm"
    assert interpret("Ян — я видел руну в руках у алтаря.", lexicon) == Statement("report", 4)
    assert interpret("Под подозрением — ян", vocabulary({2: "Ян", 3: "ЯН"})).intent == "unknown"


@pytest.mark.parametrize("memory", MEMORIES)
def test_direct_sight_dominates_hearsay_without_revealing_an_unknown_beast(memory):
    p = social.Perspective(memory=memory)
    r = [said(2, "report", 4), said(0, "", mode="sight_beast")]
    f = update(p, scene(*r, phase="voting"))
    assert not f.facts["private_sighting"] and not p.book.direct
    r.append(said(3, "", mode="sight_change"))
    f = update(p, scene(*r, phase="voting", seq=2))
    assert f.facts["private_sighting"] and p.book.suspect() == 3
    assert f.facts["vote_index"] == 6
    agenda = social.Company()(f)
    assert agenda.goals[0].recipe.steps[0].action.arguments["index"] == 6


def test_no_double_counting_relay_replay_or_duplicate_witness():
    p = social.Perspective()
    r = [said(2, "report", 4)]
    update(p, scene(*r))
    prior = p.book.risk(4)
    update(p, scene(*r, seq=2))
    assert len(p.book.events) == 1
    update(p, scene(*r, said(2, "report", 4), said(3, "relay", 4), seq=3))
    assert p.book.risk(4) == prior and not p.book.suspect()
    assert [e["status"] for e in p.book.events] == ["applied", "repeated", "relay"]
    update(p, scene(said(3, "report", 4), seq=4, offset=3))
    assert p.book.suspect() == 4 and p.book.witnesses(4) == {2, 3}
    assert p.book.events[-1]["suspect_before"] == 0


def test_personal_ledger_is_scoped_compact_and_counts_gaps():
    v = scene(said(2, "report", 3), offset=7)
    ledger = Ledger(v.watch, "A")
    ledger.observe(v, 10)
    assert ledger.counts["missed"] == 7
    for other in [scene(me=2), scene(role="vampire")]:
        with pytest.raises(ValueError):
            ledger.observe(other, 11)
    assert "Лев" not in json.dumps(list(ledger.events), ensure_ascii=False)
    assert "рун" not in json.dumps(list(ledger.events), ensure_ascii=False)
    with pytest.raises(ValueError):
        Ledger(v.watch, "A", memory="impostor")


def test_contradictions_affect_trust_without_publicising_the_private_log():
    r = [said(2, "report", 3), said(2, "report", 4)]
    p = social.Perspective()
    v = scene(*r, phase="discussion", phase_seconds_left=9)
    reply = speak(p, v)
    assert p.book.conflicts == {2} and p.book.counts["contradictions"] == 1
    assert p.book.trust(2) < .1 and p.book.trust(3) > p.book.trust(2)
    assert interpret(reply["text"], p.book.lexicon) == Statement("dispute", 2)
    assert set(reply) == {"voice", "text"}


def test_private_agreement_changes_the_next_plan_but_bystander_does_not_join():
    invitation = said(1, "invite_kit", target=2, mode="aside")
    reply = said(2, "accept_kit", target=1, mode="aside")
    p = social.Perspective(clock=lambda: 20.)
    args = speak(p, scene(invitation, me=2, people=[participant(1)]))
    assert args["target"] == 1 and args["voice"] == "aside"
    assert p.book.assignment == ""
    f = update(p, scene(invitation, reply, me=2, seq=2))
    assert p.book.assignment == "kit" and p.book.allies == {1}
    assert any(g.name == "pledged_kit" and g.feasible(f) for g in social.Company()(f).goals)
    q = social.Perspective()
    update(q, scene({**invitation, "kind": "whisper"}, {**reply, "kind": "whisper"}, me=3))
    assert q.book.counts["overheard"] == 2 and not q.book.allies
    assert q.book.exposed(2, Statement("invite_kit")) and not q.book.exposed(4, Statement("invite_kit"))


def test_out_of_range_reply_cannot_widen_the_whisper():
    p = social.Perspective(clock=lambda: 20.)
    heard = said(1, "invite_watch", target=2, mode="whisper")
    assert speak(p, scene(heard, me=2, people=[participant(1, addressable=["talk"])])) is None
    assert not p.initiative.log


def test_foreign_words_can_prompt_a_check_but_cannot_spend_a_bandage():
    p = social.Perspective(clock=lambda: 20.)
    msg = said(2, "request", mode="call", place="shop")
    f = update(p, scene(msg, inventory=[KIT]))
    assert f.facts["heard_request"] and social.urgency(f) == 79
    goals = {g.name: g for g in social.Company()(f).goals}
    assert goals["answer"].recipe.steps[0].action.arguments["x"] == 500.
    assert "rescue" not in goals
    assert "heard_request" in f.facts
    old = update(p, scene(msg, seq=2, inventory=[KIT]))
    p.clock = lambda: 40.
    expired = update(p, scene(msg, seq=3, inventory=[KIT]))
    assert old.facts["heard_request"] and not expired.facts["heard_request"]


def test_consistent_bluff_or_deliberate_silence_under_pressure():
    p = social.Perspective(clock=lambda: 20.)
    args = dict(role="vampire", phase="discussion", phase_seconds_left=14)
    reply = speak(p, scene(**args))
    note = interpret(reply["text"], p.book.lexicon)
    assert note.first_hand and note.subject in p.book.others
    rows = [said(1, "report", note.subject, mode="council", age=4.)]
    again = scene(*rows, role="vampire", phase="discussion", phase_seconds_left=8, seq=2)
    challenge = speak(p, again, 22)
    assert interpret(challenge["text"], p.book.lexicon) == Statement("accuse", note.subject)
    q = social.Perspective(clock=lambda: 20.)
    pressed = [said(i, "report", 1, mode="council") for i in [2, 3]]
    pressed.append(said(1, "deny", mode="council", age=3.))
    assert speak(q, scene(*pressed, **args)) is None
    assert q.initiative.log[-1]["choice"] == "silence"


def test_first_speech_can_be_withheld_and_never_retried_in_a_loop():
    p = social.Perspective(select=lambda frame, choice: "silence", clock=lambda: 10)
    for i in range(10):
        assert speak(p, scene(people=[participant(2)], seq=i+1), 10+i) is None
    assert len(p.initiative.log) == 1 and p.initiative.log[0]["status"] == "withheld"


def test_a_compromised_selector_cannot_create_a_public_command():
    p = social.Perspective(select=lambda frame, choice: "transmit secrets", clock=lambda: 10)
    speech = speak(p, scene(people=[participant(2)]))
    assert "transmit" not in speech["text"]
    assert speech["target"] == 2 and p.initiative.log[0]["source"] == "rules"


def test_work_agenda_cannot_select_an_operation_from_the_speech_lane():
    v = scene(people=[participant(2)])
    p = social.Perspective(clock=lambda: 5.)
    f = update(p, v)
    assert "vigil.say" not in f.legal
    assert not any(name == "vigil.say" for name in social.WORK)
    assert set(f.legal) <= set(social.WORK)


@pytest.mark.parametrize("mode", ("aside", "whisper"))
async def test_concurrent_social_loop_ends_at_authoritative_terminal_without_leaking_text(registry, mode):
    import asyncio
    from vigil_cases import acknowledge, connection, observe
    guest = await connection(registry)
    available = list(VOICES) if mode == "aside" else ["talk", "whisper", "call"]
    v = scene(people=[participant(2, addressable=available)], voices=available)
    async def read():
        return await observe(guest, clock=.30, works=2, inventory=[KIT], earshot=v.watch.earshot,
                             players=4, coins=0, nearby={"people": list(v.nearby.people)},
                             available=[pb.ACTION_KIND_SAY])
    try:
        async with asyncio.timeout(3):
            await read()
            play = asyncio.create_task(social.participate(guest, seconds=2, limit=3))
            cmd = await acknowledge(guest)
            assert isinstance(cmd, pb.VoiceCommand) and cmd.target == 2 and cmd.voice == mode
            v.watch.earshot.recent.add(day=1, number=1, person=1, target=2, words=cmd.text, kind=mode)
            await read()
            await asyncio.sleep(.05)
            await observe(guest, phase="ended", result="village")
            agent, outlook = await play
            assert agent.activity.outcome == "village" and outlook.book.sent["invite_kit"] == 1
            assert outlook.initiative.log[0]["status"] == "succeeded"
            assert cmd.text not in str(guest.summary())
    finally:
        guest.close()


def test_late_unseen_casualty_only_triggers_investigation():
    p = social.Perspective(clock=lambda: 5.)
    update(p, scene(phase="night", inventory=[KIT], people=[participant(2, x=230, wounded=True)]))
    p.clock = lambda: 9.
    f = update(p, scene(phase="night", inventory=[KIT], seq=2))
    goals = {g.name: g for g in social.Company()(f).goals}
    assert "return" in goals and "rescue" not in goals
    assert goals["return"].recipe.steps[0].action.name == "vigil.navigate"
    p.clock = lambda: 35.
    f = update(p, scene(phase="night", inventory=[KIT], seq=3))
    assert not f.facts["return_id"]


def test_overheard_pledge_selects_a_reachable_contact_without_creating_an_ally():
    scout = said(3, "accept_watch", mode="whisper", target=2, age=40.)
    helper = said(4, "accept_kit", mode="whisper", target=2, age=40.)
    p = social.Perspective(clock=lambda: 50.)
    crew = [participant(2), participant(3, x=116), participant(4, x=124)]
    args = speak(p, scene(scout, helper, start=.60, people=crew), 50)
    assert args["target"] == 3 and p.initiative.log[-1]["reply"] == 1
    assert p.initiative.log[-1]["choice"] == "follow_up" and not p.book.allies
    crew[0]["wounded"] = True
    args = speak(p, scene(scout, helper, seq=2, start=.65, people=crew), 55)
    assert args["target"] == 4 and p.initiative.log[-1]["reply"] == 2
    assert p.initiative.log[-1]["choice"] == "summon" and not p.book.allies
    distant = social.Perspective(clock=lambda: 50.)
    args = speak(distant, scene(scout, helper, start=.65, people=crew[:2]), 50)
    assert "target" not in args and distant.initiative.log[-1]["choice"] == "request"


def test_witness_replies_to_challenge_without_making_it_a_second_sighting():
    rows = (said(2, "", mode="sight_rune", age=30.), said(1, "report", 2, mode="council", age=5.),
            said(3, "challenge", mode="council", age=1.))
    p = social.Perspective(clock=lambda: 50.)
    answer = speak(p, scene(*rows, phase="discussion", phase_seconds_left=12), 50)
    assert interpret(answer["text"], p.book.lexicon) == Statement("confirm")
    assert p.initiative.log[-1]["reply"] == 3
    q = social.Perspective(clock=lambda: 50.)
    update(q, scene(*rows[1:], phase="discussion", me=4))
    before = q.book.estimates
    echo = said(1, "confirm", mode="council")
    update(q, scene(*rows[1:], echo, phase="discussion", me=4, seq=2))
    assert q.book.estimates == before and q.book.witnesses(2) == {1}


def test_advice_can_redirect_job_but_cannot_supply_arbitrary_words_or_targets():
    from actor_vigil.counsel import Counsel
    for desired, sent in (("invite_bell", "invite_bell"), ("За мной!", "invite_kit"), ("accuse", "invite_kit")):
        chooser = Counsel(lambda key, labels: desired)
        p = social.Perspective(select=chooser)
        reply = speak(p, scene(people=[participant(2)]))
        assert interpret(reply["text"], p.book.lexicon).intent == sent and reply["target"] == 2
        assert chooser.decisions[0]["key"] == "supplies" and chooser.decisions[0]["default"] == "invite_kit"
        assert "За мной!" not in str(chooser.decisions)


def test_vote_is_cached_for_the_same_evidence_and_cannot_override_a_sighting():
    from actor_vigil.counsel import Counsel
    chooser = Counsel(lambda key, labels: "speaker")
    p = social.Perspective(select=chooser)
    claim = said(3, "report", 4, mode="council")
    for seq in range(1, 5):
        frame = update(p, scene(claim, phase="voting", seq=seq))
        assert frame.facts["vote_ref"] == 3 and frame.facts["vote_index"] == 6
    assert len(chooser.decisions) == 1 and chooser.decisions[0]["key"] == "vote_one"
    frame = update(p, scene(claim, said(4, "", mode="sight_change"), phase="voting", seq=6))
    assert frame.facts["vote_ref"] == 4 and len(chooser.decisions) == 1


def test_evidence_routing_distinguishes_an_alibi_from_multiple_sources():
    from actor_vigil.counsel import Counsel
    for msgs, expected in [
        ([said(3, "deny")], None),
        ([said(3, "report", 1)], "vote_wrong"),
        ([said(2, "report", 3), said(4, "report", 3)], "vote_multiple"),
        ([said(2, "report", 3), said(3, "report", 2)], "vote_opposed"),
    ]:
        chooser = Counsel(lambda key, labels: "abstain")
        p = social.Perspective(select=chooser)
        f = update(p, scene(*msgs, phase="voting"))
        assert f.facts["vote_ref"] == 0
        assert [d["key"] for d in chooser.decisions] == ([expected] if expected else [])


async def test_live_speech_waits_only_for_an_eligible_turn_and_checks_the_receiver_again():
    import asyncio
    from actor_vigil.live import LiveSpeaker
    from actor_research.live import question
    emitted = []
    async def answer(cue):
        emitted.append(question(cue, 731))
        return "invite_bell"
    speaker = LiveSpeaker(answer)
    p = social.Perspective(select=speaker, clock=lambda: 20.)
    try:
        one = scene(people=[participant(2)])
        assert speak(p, one) is None
        assert p.initiative.handled == set() and not p.initiative.log
        await asyncio.sleep(0)
        assert all(n not in emitted[0].present() for n in NAMES.values())
        # A different listener cannot inherit the deferred invitation.
        assert speak(p, scene(seq=2, people=[participant(4)])) is None
        # A new receipt invalidates advice even if the same partner returns.
        current = scene(said(3, "ask", mode="talk"), seq=3, people=[participant(2)])
        args = speak(p, current)
        assert interpret(args["text"], p.book.lexicon).intent == "invite_kit"
        assert speaker.gate.metrics["stale"] == 1
    finally:
        await speaker.close()


async def test_local_model_advice_is_used_before_deadline_but_never_delays_a_warning():
    import asyncio
    from actor_vigil.live import LiveSpeaker
    async def answer(cue):
        return "invite_bell"
    speaker = LiveSpeaker(answer)
    p = social.Perspective(select=speaker, clock=lambda: 20.)
    try:
        assert speak(p, scene(people=[participant(2)])) is None
        await asyncio.sleep(0)
        args = speak(p, scene(people=[participant(2)], seq=2))
        assert interpret(args["text"], p.book.lexicon).intent == "invite_bell"
        emergency = scene(phase="night", seq=3, people=[participant(2), participant(10000, addressable=())])
        alert = speak(p, emergency, 21.)
        assert alert["voice"] == "call"
        assert speaker.gate.metrics["accepted"] == speaker.gate.metrics["requested"] == 1
    finally:
        await speaker.close()
