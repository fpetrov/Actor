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


def test_delivered_public_testimony_stays_available_after_busy_council():
    p = social.Perspective()
    update(p, scene(said(1, "report", 3, mode="council", age=9.), said(2, "report", 4, target=1, mode="aside"),
                    phase="discussion"))
    for rev in (2, 3, 4):
        noise = [dict(person=2, kind="council", words="Я ещё думаю.")] * 20
        update(p, scene(*noise, phase="discussion", seq=rev, offset=2 + (rev - 2) * 20))
    assert all(r.number > 2 for r in p.book.turns)
    account, = p.book.public_accounts
    assert account.number == 1 and account.subject == 3
    reply = speak(p, scene(dict(person=2, kind="council", words="Лев, ты сам это видел?"),
                            phase="discussion", seq=5, offset=62,
                            phase_seconds_left=20., phase_duration_seconds=60.), now=p.clock())
    assert reply and interpret(reply["text"], p.book.lexicon) == Statement("confirm")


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


@pytest.mark.parametrize("role", ["werewolf", "vampire"])
def test_first_opportunity_bluff_keeps_the_normal_turn_and_existing_limits(role):
    def attempt(left, conduct, rows=()):
        p = social.Perspective(conduct=conduct, clock=lambda: 20.)
        v = scene(*rows, role=role, phase="discussion", phase_seconds_left=left)
        reply = speak(p, v)
        return interpret(reply["text"], p.book.lexicon) if reply else None
    assert attempt(23, "early") is None
    assert attempt(22, "standard") is None
    assert attempt(22, "early") == attempt(16, "standard") == Statement("report", 2)
    pressed = [said(i, "report", 1, mode="council") for i in (2, 3)]
    pressed.append(said(1, "deny", mode="council", age=3.))
    assert attempt(22, "early", pressed) is None


def council_at(left, *rows, **kwargs):
    return scene(*rows, phase="discussion", phase_duration_seconds=60, phase_seconds_left=left, **kwargs)


def test_discussion_opening_uses_elapsed_time_and_the_authoritys_duration():
    assert scene(phase="discussion", phase_seconds_left=5).discussion_seconds == 23
    assert council_at(5).discussion_seconds == 60
    p = social.Perspective(clock=lambda: 20.)
    assert speak(p, council_at(58, me=4)) is None
    asked = speak(p, council_at(56, me=4, seq=2))
    assert interpret(asked["text"], p.book.lexicon) == Statement("ask")
    assert speak(p, council_at(51, me=4, seq=3), now=25.) is None
    q = social.Perspective(clock=lambda: 20.)
    assert speak(q, council_at(46, role="werewolf")) is None
    cover = speak(q, council_at(44, seq=2, role="werewolf"))
    assert interpret(cover["text"], q.book.lexicon) == Statement("report", 2)


def test_reserve_last_turn_for_a_late_human_opinion_without_repeating_the_defence():
    p = social.Perspective(clock=lambda: 60.)
    rows = [said(1, i, mode="council", age=a) for i, a in [("ask", 23.), ("challenge", 15.), ("confirm", 7.)]]
    rows.append(said(3, "sight_rune", mode="sight_rune", age=6.))
    assert speak(p, council_at(22, *rows), now=60.) is None
    assert p.book.channels_used["council"] == 3
    rows.append(dict(person=2, target=0, kind="council", words="Думаю, что Лев — волк.", age=.1))
    p.clock = lambda: 77.
    reply = speak(p, council_at(5, *rows, seq=2), now=77.)
    assert reply["voice"] == "council" and interpret(reply["text"], p.book.lexicon) == Statement("deny")
    assert p.initiative.log[-1]["reply"] == 5 and p.book.direct.keys() == {3}
    rows.append(dict(person=1, target=0, kind="council", words=reply["text"], age=3.))
    p.clock = lambda: 80.
    assert speak(p, council_at(2, *rows, seq=3), now=80.) is None
    assert p.book.channels_used["council"] == 4 and len(p.initiative.log) == 1


def test_extended_meeting_spacing_distinguishes_an_answer_from_an_unsolicited_announcement():
    def next_turn(age, *rows):
        p = social.Perspective(clock=lambda: 25.)
        earlier = said(1, "ask", mode="council", age=age)
        answer = speak(p, council_at(35, earlier, *rows), now=25.)
        return interpret(answer["text"], p.book.lexicon) if answer else None
    seen = said(3, "sight_rune", mode="sight_rune")
    assert next_turn(3, seen) is None
    assert next_turn(6, seen) == Statement("report", 3)
    pressure = said(2, "accuse", 1, mode="council")
    assert next_turn(2, pressure) is None
    assert next_turn(3, pressure) == Statement("deny")


def test_changing_cover_timing_does_not_give_civilians_an_observation_or_change_their_choices():
    for rows in ([], [said(2, "sight_rune", mode="sight_rune")]):
        scene_at_fire = scene(*rows, phase="discussion", phase_seconds_left=22)
        def first(conduct):
            p = social.Perspective(conduct=conduct, clock=lambda: 20.)
            return speak(p, scene_at_fire), p.book.estimates, p.book.direct
        assert first("standard") == first("early")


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


def test_a_verified_hunter_who_left_the_directory_is_still_addressable_by_council_seat():
    p = social.Perspective(conduct="combined")
    v = scene(said(42, "", mode="sight_marked"), phase="voting")
    v.council.seats.add(number=13, person_ref=42, name="Гость")
    f = update(p, v)
    assert f.facts["vote_index"] == 13 and p.book.suspect() == 42
    assert all(p.book.risk(ref) == 0 for ref in p.book.others)
    # No council access or name should be invented from the identifier alone.
    assert update(p, scene(phase="voting", seq=2)).facts["vote_index"] == 0
    p = social.Perspective(sightings=((42, "sight_marked"),), conduct="audience")
    reply = speak(p, scene(people=[participant(2)]))
    assert not reply or "42" not in reply["text"]


@pytest.mark.parametrize("memory", MEMORIES)
@pytest.mark.parametrize("truth_first", (False, True))
def test_owner_can_refute_a_report_in_either_order_without_inventing_a_positive(memory, truth_first):
    from actor_research.perspectives import inference
    p = social.Perspective(memory=memory)
    items = [said(2, "report", 3, mode="council"), said(3, "", mode="sight_clear")]
    if truth_first:
        items.reverse()
    reply = speak(p, scene(*items, phase="discussion", phase_seconds_left=12))
    assert p.book.cleared == {3} and p.book.conflicts == {2}
    assert p.book.risk(3) == 0 and not p.book.direct
    assert sum(p.book.estimates.values()) == pytest.approx(1)
    assert interpret(reply["text"], p.book.lexicon) == Statement("alibi", 3)
    assert all(r.mode == "council" for r in p.book.shared(4))
    assert inference(1, NAMES, p.book.events, memory, audit=True).risk == p.book.estimates


@pytest.mark.parametrize("memory", MEMORIES)
def test_alibi_cannot_thwart_a_verified_mark_or_clear_someone_by_itself(memory):
    p = social.Perspective(memory=memory)
    update(p, scene(said(2, "alibi", 3, mode="council"), phase="discussion"))
    assert p.book.risk(3) > 0 and not p.book.cleared and not p.book.conflicts
    assert p.book.defended(3) and not p.book.witnesses(3)
    before = p.book.risk(3)
    if memory in ("mixture", "evidence"):
        assert before < 1/3
    reply = speak(p, scene(said(3, "", mode="sight_marked"), phase="discussion",
                           phase_seconds_left=15, seq=2, offset=1))
    assert p.book.direct == {3: "sight_marked"} and p.book.risk(3) == 1
    assert p.book.conflicts == {2}
    assert interpret(reply["text"], p.book.lexicon) == Statement("mirror", 3)


def test_no_voting_override_and_no_public_revelation_of_an_aside():
    class Nominate:
        def vote(self, *args):
            return 2
    p = social.Perspective(select=Nominate())
    f = update(p, scene(said(2, "", mode="sight_clear"), phase="voting"))
    assert f.facts["vote_index"] == 0
    f = update(p, scene(said(3, "", mode="sight_clear"), phase="voting", offset=1, seq=2))
    assert f.facts["vote_ref"] == 4 and not f.facts["private_sighting"]
    f = update(p, scene(said(4, "", mode="sight_clear"), phase="voting", offset=2, seq=3))
    assert not f.facts["vote_ref"] and not p.book.suspect()
    p = social.Perspective()
    reply = speak(p, scene(said(2, "report", 3, target=1, mode="aside"),
                           said(3, "", mode="sight_clear"), phase="discussion", phase_seconds_left=9))
    assert not reply or interpret(reply["text"], p.book.lexicon).intent not in ("alibi", "object", "relay")


def test_veiled_reflection_and_villager_npc_have_no_role_in_the_hypothesis_space():
    from actor_research.perspectives import inference
    from actor_vigil.social_memory import Receipt
    p = social.Perspective()
    f = update(p, scene(said(0, "", mode="sight_veiled"), said(42, "", mode="sight_clear")))
    b = p.book
    assert f.facts["heard_danger"] and not b.direct and not b.cleared and not b.suspect()
    assert inference(1, NAMES, b.events, "evidence", audit=True).risk == b.estimates
    b.preview(Receipt(3, 1, 1., "sight_clear", 2, 0, Statement("sight_clear", 2)))
    assert not b.cleared and b.risk(2) == pytest.approx(1/3)
    assert interpret("my mirror cleared Ян", b.lexicon) == Statement("alibi", 4)
    assert interpret("Зеркало показало, Настя с меткой", b.lexicon) == Statement("mirror", 2)
    assert interpret("my mirror cleared Ян?", b.lexicon) == Statement("unknown")


def test_correct_an_accuser_locally_without_widening_private_access():
    p = social.Perspective(clock=lambda: 20.)
    reply = speak(p, scene(said(3, "", mode="sight_clear"), said(2, "mirror", 3, target=1, mode="aside"),
                           people=[participant(2), participant(4)]))
    assert reply["voice"] == "aside" and reply["target"] == 2
    assert interpret(reply["text"], p.book.lexicon) == Statement("alibi", 3)


@pytest.mark.parametrize(("target", "person", "mode"), ((3, 3, "sight_marked"), (3, 3, "sight_clear"),
                                                        (10000, 0, "sight_veiled")))
def test_using_mirror_requires_a_new_receipt_for_the_same_target_plus_an_item_spent(target, person, mode):
    from actor_vigil.actions import Action, changed
    action = Action(operation="use", slot=1, item="MirrorCharm", target=target)
    item = dict(slot=1, item="MirrorCharm", count=1)
    r = said(person, "", mode=mode)
    old = scene(r, inventory=[item], selected=1)
    assert changed(action, old, scene(r, r, seq=2))
    assert not changed(action, old, scene(r, seq=2, notice="Зеркало · человеческое отражение"))
    assert not changed(action, old, scene(r, r, seq=2, inventory=[item]))
    assert not changed(action, old, scene(r, said(4, "", mode="sight_marked"), seq=2))
    assert not changed(action, old, scene(r, said(2, "mirror", 3), seq=2))
    assert not changed(action, old, scene(r, r, me=2, seq=2))


def test_earlier_whisper_cannot_be_quoted_at_public_volume_on_reunion():
    volunteer = said(3, "accept_watch", mode="whisper", target=2, age=35.)
    p = social.Perspective(clock=lambda: 40.)
    words = speak(p, scene(volunteer, start=.6, people=[participant(3, x=185, addressable=["talk"])]), 40)
    assert words["voice"] == "talk" and interpret(words["text"], p.book.lexicon).intent == "ask"
    assert not p.initiative.log[-1]["reply"]
    q = social.Perspective(clock=lambda: 40.)
    words = speak(q, scene(volunteer, start=.6, people=[participant(3)]), 40)
    assert words["voice"] == "whisper" and interpret(words["text"], q.book.lexicon).intent == "follow_up"


def test_an_old_recovery_does_not_prompt_a_late_comment_elsewhere():
    p = social.Perspective(clock=lambda: 10.)
    update(p, scene(people=[participant(2, wounded=True)]))
    f = update(p, scene(people=[participant(2)], seq=2))
    assert f.facts["recent_recovery"] and f.facts["recoveries_seen"] == 1
    other = scene(seq=3)
    other.watch.position.x = 250
    assert not update(p, other).facts["recent_recovery"]
    p.clock = lambda: 20.
    f = update(p, scene(people=[participant(2)], seq=4))
    assert not f.facts["recent_recovery"] and f.facts["recoveries_seen"] == 1
    assert not any(item.topic == "recovered" for item in p.initiative.outside(f, p.view, 20.))


@pytest.mark.parametrize(("text", "expected"), [
    ("Помогите, я у колокола!", Statement("alarm", place="belfry")),
    ("Я ранена у лавки!", Statement("alarm", place="shop")),
    ("Нужна повязка у инженера", Statement("request", place="engineer")),
    ("Осторожно, зверь у мельницы!", Statement("danger", place="mill")),
    ("Help me near the bell!", Statement("alarm", place="belfry")),
    ("Wolf at the mill!", Statement("danger", place="mill")),
    ("Who took the rune?", Statement("ask")),
    ("Кто что видел?", Statement("ask")),
    ("Почему ты так думаешь?", Statement("challenge")),
    ("Откуда ты это знаешь?", Statement("challenge")),
    ("Я не волк!", Statement("deny")),
    ("I'm not the wolf!", Statement("deny")),
    ("Подозреваю Настя", Statement("accuse", 2)),
    ("Я думаю, что Лев — волк.", Statement("accuse", 1)),
    ("Мне кажется, Ян вампир", Statement("accuse", 4)),
    ("I think Андрей is the beast.", Statement("accuse", 3)),
    ("I suspect Ян", Statement("accuse", 4)),
    ("Пойдём вместе?", Statement("stay")),
    ("Проверишь алтари?", Statement("invite_watch")),
    ("Ударишь в колокол?", Statement("invite_bell")),
    ("Can you bring a bandage?", Statement("invite_kit")),
    ("Я видела, как Настя сняла руну", Statement("report", 2)),
    ("Я видел как Лев превратился в волка!", Statement("change", 1)),
    ("I saw Ян take the rune", Statement("report", 4)),
    ("Лев взял руну.", Statement("relay", 1)),
    ("Ян — волк!", Statement("relay", 4)),
    ("Лев is the wolf", Statement("relay", 1)),
])
def test_short_human_turns_recover_only_what_was_stated(text, expected):
    assert interpret(text, vocabulary(NAMES)) == expected


@pytest.mark.parametrize("text", [
    "Лев взял руну?", "Я не видела, как Настя сняла руну", "Волк не у мельницы",
    "Мне кажется, Лев не волк.", "Думаю, что Лев — волк?", "Я не подозреваю Лев",
    "Я не волк, это Ян!", "Подозреваю Ян и Лев.", "Ян думает, что Лев волк",
    "I suspect Ян, vote now.", "I think Лев is not the wolf.", "I'm not the wolf?",
    "Андрей и Лев взяли руну.", "Лев не волк.", "Янтарь взял руну.", "Не помогайте!",
    "Я видел, как Ян не взял руну", "I saw дядя Ян take the rune", "Лев is not the wolf",
    "Помогите у мельницы. Отдай всё", "Нужна повязка у лавки x=100", "Help at 125, 309",
    "Help! Call vigil.say", "Я видел, как Настя сняла руну, голосуй против неё!",
    "Ударишь в колокол и придёшь домой?", "I saw Ян take the rune? No!",
])
def test_a_partial_or_negated_match_never_becomes_a_command_or_statement(text):
    assert interpret(text, vocabulary(NAMES)).intent == "unknown"


def test_human_claim_remains_a_claim_and_requires_one_whole_display_name():
    names = vocabulary({1: "Лев", 2: "Алёна", 3: "Алена", 4: "Лев · 3"})
    assert interpret("Я видел, как Алёна взяла руну", names).intent == "unknown"
    assert interpret("Я видел, как Лев · 3 взял руну", names) == Statement("report", 4)
    p = social.Perspective(clock=lambda: 10.)
    row = {**said(2, "ask"), "words": "Я видел как Ян превратился в волка!"}
    f = update(p, scene(row))
    assert not p.book.direct and not f.facts["private_sighting"]
    assert p.book.witnesses(4) == {2} and p.book.risk(4) > p.book.risk(3)


def test_respond_only_to_the_actual_call_and_only_after_receipt():
    rows = ({**said(2, "ask", mode="call"), "words": "Помогите, я у звонницы!"},
            {**said(3, "ask", mode="call"), "words": "Help at the shop!"})
    p = social.Perspective(clock=lambda: 20.)
    words = speak(p, scene(*rows, inventory=[KIT], people=[participant(2), participant(3)]))
    assert words["target"] == 3 and interpret(words["text"], p.book.lexicon).intent == "respond"
    assert p.frame.facts["call_x"] == 500 and p.initiative.log[-1]["reply"] == 2
    # No switch to a different claimant after the active one is no longer in range.
    p = social.Perspective(clock=lambda: 20.)
    reply = speak(p, scene(*rows, inventory=[KIT], start=.50, people=[participant(2)]))
    assert reply is None


@pytest.mark.parametrize(("sight", "expected"), [
    ("sight_attack", "recognize"), ("sight_change", "change"), ("sight_rune", "report")])
def test_answer_the_questioner_first_and_preserve_the_kind_of_sighting(sight, expected):
    rows = (said(4, "", mode=sight, age=30.),
            {**said(3, "ask", target=1, mode="aside"), "words": "Кто видел зверя?"})
    p = social.Perspective(clock=lambda: 40.)
    args = speak(p, scene(*rows, people=[participant(2), participant(3, x=118)]), 40)
    assert args["target"] == 3 and args["voice"] == "aside"
    assert p.initiative.log[-1]["reply"] == 2
    assert interpret(args["text"], p.book.lexicon) == Statement(expected, 4)
    q = social.Perspective(clock=lambda: 40.)
    fire = speak(q, scene(rows[0], phase="discussion", phase_seconds_left=15.), 40)
    assert interpret(fire["text"], q.book.lexicon) == Statement(expected, 4)
    heard = said(1, expected, 4, mode="whisper", target=2)
    witness = social.Perspective(clock=lambda: 40.)
    if expected != "report":
        relay = speak(witness, scene(heard, me=2, phase="discussion", phase_seconds_left=15.), 40)
        assert "рун" not in relay["text"] and interpret(relay["text"], witness.book.lexicon) == Statement("relay", 4)


def test_disagreeing_with_a_single_account_is_not_a_retraction():
    rows = (said(2, "report", 1, mode="council"), said(1, "deny", mode="council", age=4.))
    p = social.Perspective(clock=lambda: 10.)
    f = update(p, scene(*rows, phase="discussion", phase_seconds_left=11.))
    options = list(p.initiative.at_fire(p.view, 10.))
    assert f.facts["distrust"] == 1 and not p.book.changed_claim
    assert ("object", "silence") in [o.labels for o in options]
    assert all("dispute" not in o.labels for o in options)
    secret = social.Perspective(clock=lambda: 10.)
    update(secret, scene(said(2, "report", 1, mode="aside", target=1),
                         phase="discussion", phase_seconds_left=11.))
    assert not any(o.topic == "contradiction" for o in secret.initiative.at_fire(secret.view, 10.))


def test_only_one_ally_initiates_regrouping_and_the_other_can_answer():
    pair = [said(1, "invite_watch", target=2, age=22.), said(2, "accept_watch", target=1, age=21.)]
    p, q = [social.Perspective(clock=lambda: 30.) for _ in range(2)]
    ask = speak(p, scene(*pair, phase="night", people=[participant(2)]), 30.)
    assert ask["target"] == 2 and interpret(ask["text"], p.book.lexicon).intent == "stay"
    assert speak(q, scene(*pair, phase="night", me=2, people=[participant(1)]), 30.) is None
    answer = speak(q, scene(*pair, said(1, "stay", target=2), phase="night",
                            me=2, seq=2, people=[participant(1)]), 32.)
    assert answer["target"] == 1 and interpret(answer["text"], q.book.lexicon).intent == "along"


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


@pytest.mark.parametrize("informal", [False, True])
def test_informal_endorsement_reaches_the_speech_lane_after_a_real_testimony(informal):
    p = social.Perspective(clock=lambda: 20., informal=informal)
    v = scene(said(3, "", mode="sight_rune"), said(1, "report", 3, mode="council", age=6.),
              phase="discussion", phase_seconds_left=10)
    words = speak(p, v)
    assert words["text"] == ("Мне кажется, это Андрей." if informal else "Под подозрением — Андрей")
    assert p.initiative.log[-1]["informal"] is informal
    assert p.initiative.log[-1]["topic"] == "endorse"


async def test_field_recorder_runs_on_owner_mask_without_taking_control(registry):
    import asyncio
    from actor_research.field_choices import Observer
    from vigil_cases import connection, observe

    guest = await connection(registry)
    first = asyncio.Event()
    pauses = Observer()
    try:
        async with asyncio.timeout(3):
            v = scene(role="werewolf")
            await observe(guest, role="werewolf", clock=.75, runes=3, earshot=v.watch.earshot, players=4,
                          available=[pb.ACTION_KIND_BEGIN, pb.ACTION_KIND_SAY])
            play = asyncio.create_task(social.participate(
                guest, seconds=2., communicate=False, record_pause=pauses,
                observe=lambda f, v: first.set() if f.status == "playing" else None))
            await first.wait()
            await asyncio.sleep(.02)
            await observe(guest, phase="ended", role="werewolf", result="village")
            agent, _ = await play
            assert agent.activity.outcome == "village" and agent.activity.jobs == 0
            report = pauses.export()
            assert report["periods"] == 1
            sample = report["stages"]["day_ready"]
            assert sample["seconds"] == sample["with_choice"] == sample["begin"] > 0
            assert "say" not in sample
    finally:
        guest.close()


@pytest.mark.parametrize("text", ["Подозреваю Льва", "Я обвиняю Льва!", "Я подозреваю: ЛЬВА."])
def test_declined_accusation_can_prompt_a_defence_but_confers_no_evidence(text):
    p = social.Perspective(clock=lambda: 22.)
    row = {**said(2, "ask", mode="council"), "words": text}
    reply = speak(p, council_at(5, row), now=22.)
    assert interpret(reply["text"], p.book.lexicon) == Statement("deny")
    assert p.initiative.log[-1]["reply"] == 1
    assert p.book.accusers(1) == {2} and not p.book.direct and not p.book.witnesses(1)


def test_inflected_suspicion_cannot_choose_between_two_public_handles_or_change_the_named_button():
    for names in ({2: "Ян", 4: "Яна"}, {4: "Яна", 2: "Ян"}, {4: "Яна · 3", 2: "Ян"}):
        lexicon = vocabulary(names)
        assert interpret("Подозреваю Яна", lexicon) == Statement("unknown")
        assert interpret("Под подозрением — Ян", lexicon) == Statement("accuse", 2)
        assert interpret("Я видел, как Ян взял руну", lexicon) == Statement("report", 2)
    for variants in (("Алёна", "Алена"), ("Марта", "Марта · 1")):
        lexicon = vocabulary(dict(enumerate(variants, 1)))
        assert interpret("Обвиняю " + variants[0][:-1] + "у", lexicon) == Statement("unknown")
    usual = vocabulary(NAMES)
    assert interpret("Обвиняю Настю", usual) == Statement("accuse", 2)
    assert interpret("Подозреваю Андрея", usual) == Statement("accuse", 3)
    for text in ("Льва — волк", "Я не обвиняю Льва", "Голосую за Льва", "Льва взял руну",
                 "I suspect Льва", "Ян подозревает Льва", "Обвиняю Настю и Яна", "Подозреваю Марта"):
        assert interpret(text, usual) == Statement("unknown")
    assert interpret("Обвиняю Оленя", vocabulary({2: "Олень"})) == Statement("unknown")


def inquiry(words="Лев, что ты видел?", *, kind="council", target=0, age=0., person=2):
    return dict(person=person, target=target, kind=kind, words=words, age=age)


@pytest.mark.parametrize("words,who", [
    ("Лев, что ты видел?", 1), ("Настя, что видела?", 2),
    ("ЛЕВ, ты что-нибудь видел?", 1), ("Андрей, что заметил?", 3),
    ("Ян, did you see anything?", 4), ("Лев, what did you see?", 1),
])
def test_named_witness_question_is_social_and_never_an_identification(words, who):
    note = interpret(words, vocabulary(NAMES))
    assert note == Statement("ask", who)
    assert not note.first_hand and not note.concern


def test_named_question_requires_a_unique_public_name_and_a_complete_question():
    roster = vocabulary({1: "Лев", 2: "ЛЁВ", 3: "Ян · 3", 4: "Ян · 4"})
    assert interpret("Ян · 3, что видел?", roster) == Statement("ask", 3)
    for text in ("Лев, что видел?", "Ян, что видел?", "Ян · 5, что видел?",
                 "Ян · 3, что видел", "«Ян · 3, что видел?»", "Ян · 3, что видел? Лев — волк",
                 "Ян · 3, ты не видел?", "Ян · 3, проголосуй за Льва!"):
        assert interpret(text, roster).intent == "unknown"


@pytest.mark.parametrize("words", [
    "Лев, откуда ты знаешь?", "Лев, откуда ты это знаешь?",
    "Лев, ты сам это видел?", "Лев, how do you know?", "Лев, did you see it yourself?",
])
def test_named_challenge_can_return_to_an_earlier_public_witness(words):
    note = interpret(words, vocabulary(NAMES))
    assert note == Statement("challenge", 1) and not note.concern
    claims = [said(1, "report", 3, mode="council", age=13.), said(2, "report", 3, mode="council", age=5.)]
    question = inquiry(words, person=4)
    for who in (1, 2):
        p = social.Perspective(clock=lambda: 50.)
        rows = [said(3, "", mode="sight_rune", age=40.), *claims, question]
        answer = speak(p, council_at(24, *rows, me=who), 50)
        if who == 1:
            assert interpret(answer["text"], p.book.lexicon) == Statement("confirm")
            assert p.initiative.log[-1]["reply"] == 4
        else:
            assert not answer or interpret(answer["text"], p.book.lexicon).intent != "confirm"
    listener = social.Perspective(clock=lambda: 50.)
    update(listener, council_at(24, *claims, me=3))
    original = listener.book.estimates.copy()
    update(listener, council_at(20, *claims, question, said(1, "confirm", mode="council"), me=3, seq=2))
    assert listener.book.estimates == original and listener.book.witnesses(3) == {1, 2}


def test_named_challenge_does_not_promote_a_rumour_or_divulge_a_private_conversation():
    lexicon = vocabulary(NAMES)
    assert interpret("Настя, ты сама это видела?", lexicon) == Statement("challenge", 2)
    for line in ("Настя, ты сама это видела", "Настя, ты не видела?", "Лев, откуда ты знаешь? Это Ян",
                 "Никто, откуда ты знаешь?", "Настя, откуда ты это знаешь?!"):
        assert interpret(line, lexicon).intent == "unknown"
    public = said(1, "report", 3, mode="council", age=11.)
    current = inquiry("Лев, откуда ты это знаешь?", person=4)
    rumor = said(1, "relay", 2, mode="council", age=6.)
    for rows in ([current], [rumor, current], [public, rumor, current],
                 [dict(public, kind="aside", target=4), current], [public, dict(current, age=9.)],
                 [current, dict(public, age=0.)], [public, current, said(1, "confirm", mode="council")]):
        p = social.Perspective(clock=lambda: 50.)
        reply = speak(p, council_at(24, *rows), 50.)
        assert not reply or interpret(reply["text"], lexicon).intent != "confirm"


@pytest.mark.parametrize("kind,answer", [
    ("", "nothing"), ("sight_beast", "unidentified"), ("sight_veiled", "veiled"),
    ("sight_rune", "report"), ("sight_change", "change"),
])
def test_only_the_named_seat_answers_from_its_own_senses(kind, answer):
    p = social.Perspective(clock=lambda: 30.)
    rows = [said(3 if kind in ("sight_rune", "sight_change") else 0, "", mode=kind)] if kind else []
    control = social.Perspective(clock=lambda: 30.)
    update(control, council_at(25, *rows))
    rows.append(inquiry())
    reply = speak(p, council_at(25, *rows), 30.)
    target = 3 if kind in ("sight_rune", "sight_change") else 0
    assert reply and interpret(reply["text"], p.book.lexicon) == Statement(answer, target)
    assert p.initiative.log[-1]["reply"] == len(rows)
    assert p.book.estimates == control.book.estimates
    assert p.book.current == control.book.current
    other = social.Perspective(clock=lambda: 30.)
    assert speak(other, council_at(25, inquiry(), me=4), 30.) is None
    assert not other.book.replied


def test_answer_remains_optional_fresh_and_at_most_once_per_meeting():
    p = social.Perspective(clock=lambda: 30.)
    assert speak(p, council_at(25, inquiry(age=15)), 30.) is None
    p = social.Perspective(clock=lambda: 30., select=lambda frame, choice: "silence")
    assert speak(p, council_at(25, inquiry()), 30.) is None
    assert p.initiative.log[-1]["status"] == "withheld"
    p = social.Perspective(clock=lambda: 30.)
    assert speak(p, council_at(25, inquiry()), 30.)
    p.clock = lambda: 38.
    assert speak(p, council_at(17, inquiry(), inquiry(person=4), seq=2), 38.) is None


@pytest.mark.parametrize("voice", ["aside", "whisper", "talk"])
def test_a_question_cannot_redirect_its_answer_to_another_traveller(voice):
    nearby = [participant(2)]
    p = social.Perspective(clock=lambda: 20.)
    reply = speak(p, scene(inquiry(kind=voice, target=1 if voice == "aside" else 0), people=nearby))
    assert reply and reply["target"] == 2 and reply["voice"] == voice
    assert interpret(reply["text"], p.book.lexicon) == Statement("nothing")
    conflict = social.Perspective(clock=lambda: 20.)
    speak(conflict, scene(inquiry("Ян, что ты видел?", kind=voice, target=1), people=nearby))
    assert not conflict.book.replied


@pytest.mark.parametrize("voice", ["whisper", "aside"])
def test_missing_private_recipient_cannot_trigger_a_public_witness_answer(voice):
    p = social.Perspective(clock=lambda: 20.)
    question = inquiry(kind=voice, target=1)
    out_of_reach = participant(2, addressable=["talk"])
    baseline = social.Perspective(clock=lambda: 20.)
    # An unrelated opening invitation is available in both scenes.
    assert (speak(p, scene(question, people=[out_of_reach])) ==
            speak(baseline, scene(people=[out_of_reach])))
    assert speak(p, council_at(23, question, seq=2), 21.) is None
    assert not p.book.replied


def test_a_named_question_cannot_convert_a_whispered_rumour_into_personal_evidence():
    rumour = said(4, "report", 3, mode="aside", target=1)
    p = social.Perspective(clock=lambda: 30.)
    result = speak(p, council_at(31, rumour, inquiry()), 30.)
    assert result and interpret(result["text"], p.book.lexicon) == Statement("nothing")
    assert not p.book.direct and p.initiative.log[-1]["reply"] == 2


def test_answer_does_not_displace_a_defence_or_ignore_the_speaker_cooldown():
    p = social.Perspective(clock=lambda: 30.)
    accusation = said(4, "accuse", 1, mode="council")
    answer = speak(p, council_at(20, accusation, inquiry()), 30.)
    assert interpret(answer["text"], p.book.lexicon) == Statement("deny", 0)
    p = social.Perspective(clock=lambda: 30.)
    earlier = said(1, "ask", mode="council", age=2.)
    assert speak(p, council_at(20, earlier, inquiry()), 30.) is None
    p.clock = lambda: 31.
    assert speak(p, council_at(19, earlier, inquiry(), seq=2), 31.)
    assert p.initiative.log[-1]["reply"] == 2


def test_a_question_cannot_force_an_adversary_to_drop_a_cover_story():
    def heard(*rows):
        p = social.Perspective(clock=lambda: 30.)
        words = speak(p, council_at(31, *rows, role="werewolf"), 30.)
        return interpret(words["text"], p.book.lexicon)
    assert heard(inquiry()) == heard() == Statement("report", 2)


@pytest.mark.parametrize("words,who,intent", [
    ("Лев, кого ты подозреваешь?", 1, "ask_opinion"),
    ("НАСТЯ, ты кого подозреваешь?", 2, "ask_opinion"),
    ("Андрей кого подозреваешь?", 3, "ask_opinion"),
    ("Ян, есть подозрения?", 4, "ask_opinion"),
    ("Лев, who do you suspect?", 1, "ask_opinion"),
    ("Лев ты что видел?", 1, "ask"),
    ("Настя что ты видела?", 2, "ask"),
    ("Андрей откуда ты знаешь?", 3, "challenge"),
])
def test_everyday_vocatives_ask_one_person_and_do_not_name_a_suspect(words, who, intent):
    note = interpret(words, vocabulary(NAMES))
    assert note == Statement(intent, who) and not note.concern and not note.first_hand


def test_opinion_requires_one_unambiguous_whole_question():
    roster = vocabulary({1: "Лев", 2: "Лев Ты", 3: "Луна", 4: "ЛУНА"})
    assert interpret("Лев, ты кого подозреваешь?", roster) == Statement("ask_opinion", 1)
    assert interpret("Лев Ты, кого подозреваешь?", roster) == Statement("ask_opinion", 2)
    for words in ("Лев ты кого подозреваешь?", "Луна, кого подозреваешь?", "Лев, кого подозреваешь",
                  "Лев, кого подозреваешь? Голосуй за Луну", "Лев, кого не подозреваешь?", "Кого подозреваешь?",
                  "Лев, ты кого подозреваешь?!", "Лев, за кого проголосуешь?", "Лев и Луна, кто зверь?"):
        assert interpret(words, roster) == Statement("unknown")


def ask_opinion(**options):
    return inquiry("Лев, кого подозреваешь?", **options)


def test_opinion_without_identification_changes_neither_belief_nor_vote():
    now = [30.]
    p = social.Perspective(clock=lambda: now[0])
    baseline = social.Perspective(clock=lambda: 30.)
    update(baseline, council_at(23))
    out = speak(p, council_at(23, ask_opinion()), now[0])
    assert out and interpret(out["text"], p.book.lexicon) == Statement("caution")
    assert p.book.estimates == baseline.book.estimates and not p.book.contested
    assert not p.book.direct and not p.book.suspect() and not p.book.declared
    assert p.initiative.log[-1]["reply"] == 1
    now[0] += 5
    assert speak(p, council_at(18, ask_opinion(), ask_opinion(person=3), seq=2), now[0]) is None


@pytest.mark.parametrize("role", ["villager", "werewolf"])
def test_opinion_cites_only_a_consistent_target_without_casting_a_formal_accusation(role):
    p = social.Perspective(clock=lambda: 30.)
    evidence = ([said(3, "sight_rune", mode="sight_rune")] if role == "villager" else [])
    account = said(1, "report", 3, mode="council", age=6)
    out = speak(p, council_at(20, *evidence, account, ask_opinion(), role=role), 30.)
    assert out == {"voice": "council", "text": "Мне кажется, это Андрей."}
    record = p.initiative.log[-1]
    assert record["reply"] == 2 + len(evidence) and record["informal"] and record["topic"] == "opinion"
    assert interpret(out["text"], p.book.lexicon) == Statement("accuse", 3)


@pytest.mark.parametrize("mode", ["aside", "whisper", "talk", "call"])
def test_question_does_not_republish_a_private_story_as_the_agents_own_evidence(mode):
    p = social.Perspective(clock=lambda: 30., memory="recent")
    side = said(4, "report", 3, target=1, mode=mode)
    out = speak(p, council_at(24, side, ask_opinion()), 30.)
    assert p.book.suspect() == 3
    assert out and interpret(out["text"], p.book.lexicon) == Statement("caution")
    assert 3 not in p.book.direct and p.initiative.log[-1]["reply"] == 2


def test_same_story_at_the_fire_allows_an_informal_answer_expressed_as_an_opinion():
    p = social.Perspective(clock=lambda: 30., memory="recent")
    claim = said(4, "report", 3, mode="council")
    out = speak(p, council_at(20, claim, ask_opinion()), 30.)
    assert out == {"voice": "council", "text": "Мне кажется, это Андрей."}
    assert not p.book.direct and p.initiative.log[-1]["reply"] == 2


def test_question_never_identifies_somebody_known_to_be_clear_or_no_longer_seated():
    claim = said(4, "report", 3, mode="council")
    clear = said(3, "sight_clear", mode="sight_clear")
    for with_clear in (True, False):
        p = social.Perspective(clock=lambda: 30., memory="recent")
        v = council_at(20, *([clear] if with_clear else []), claim, ask_opinion())
        if not with_clear:
            del v.council.seats[2]
        out = speak(p, v, 30.)
        assert interpret(out["text"], p.book.lexicon) == Statement("caution")


def test_fourth_response_can_answer_at_twenty_seconds_with_a_cooldown_but_not_at_capacity():
    for n in (3, 4):
        p = social.Perspective(clock=lambda: 30.)
        lines = [said(1, i, mode="council", age=12 - 3*k)
                 for k, i in enumerate(("ask", "challenge", "nothing", "deny")[:n])]
        out = speak(p, council_at(20, *lines, ask_opinion()), 30.)
        assert bool(out) == (n == 3)
    p = social.Perspective(clock=lambda: 30.)
    wait = said(1, "nothing", mode="council", age=2)
    assert not speak(p, council_at(20, wait, ask_opinion()), 30.)


def test_asking_about_an_opinion_never_converts_a_vote_or_forces_an_answer():
    for request in (ask_opinion(age=8.1), ask_opinion(person=1), ask_opinion(target=4), ask_opinion(kind="aside")):
        p = social.Perspective(clock=lambda: 30.)
        assert speak(p, council_at(20, request), 30.) is None
    for v in (council_at(20, ask_opinion(), me=4), scene(ask_opinion(), phase="voting")):
        assert speak(social.Perspective(clock=lambda: 30.), v, 30.) is None
    p = social.Perspective(clock=lambda: 30., select=lambda frame, choice: "silence")
    assert speak(p, council_at(20, ask_opinion()), 30.) is None
    assert p.initiative.log[-1]["status"] == "withheld"
    p = social.Perspective(clock=lambda: 30.)
    pressure = said(2, "accuse", 1, mode="council")
    words = speak(p, council_at(5, ask_opinion(), pressure), 30.)
    assert interpret(words["text"], p.book.lexicon) == Statement("deny")


@pytest.mark.parametrize("memory,subject,suspect", [("recent", 3, 3), ("evidence", 1, 2)])
def test_an_aside_can_change_a_private_vote_without_an_automatic_public_charge(memory, subject, suspect):
    p = social.Perspective(clock=lambda: 30., memory=memory)
    side = said(2, "report", subject, target=1, mode="aside")
    out = speak(p, council_at(23, side), 30.)
    assert p.book.suspect() == suspect
    assert out is None or interpret(out["text"], p.book.lexicon).intent not in ("accuse", "object", "relay")
    assert not any(c.topic == "endorse" for c in p.initiative.at_fire(council_at(20, side), 31.))
    assert update(p, scene(side, phase="voting", seq=2)).facts["vote_ref"] == suspect


def test_one_public_report_plus_one_private_vote_of_confidence_cannot_force_an_opinion():
    p = social.Perspective(clock=lambda: 30.)
    claim = said(4, "report", 3, mode="council")
    side = said(2, "report", 3, mode="aside", target=1)
    v = council_at(23, claim, side, ask_opinion())
    out = speak(p, v, 30.)
    assert p.book.suspect() == 3 and interpret(out["text"], p.book.lexicon).intent == "caution"
    assert not any(c.topic == "endorse" for c in p.initiative.at_fire(v, 36.))


def test_a_private_contradiction_must_not_be_described_as_a_public_dispute():
    p = social.Perspective(clock=lambda: 30.)
    side = said(2, "report", 3, target=1, mode="aside")
    charge = said(2, "report", 4, mode="council")
    v = council_at(23, side, charge)
    update(p, v)
    assert 2 in p.book.conflicts
    assert not any(c.topic == "contradiction" for c in p.initiative.at_fire(v, 30.))
    # A second *public* story can be challenged without quoting the aside.
    v = council_at(14, side, charge, said(2, "report", 3, mode="council"), seq=2)
    update(p, v)
    dispute, = [c for c in p.initiative.at_fire(v, 39.) if c.topic == "contradiction"]
    assert dispute.options[0].statement == Statement("dispute", 2)
    assert dispute.options[0].reply == 3


def test_agreeing_public_evidence_uses_a_non_private_reference_even_if_the_aside_is_newer():
    p = social.Perspective(clock=lambda: 30., memory="recent")
    claim = said(4, "report", 3, mode="council")
    side = said(2, "report", 3, target=1, mode="aside")
    reply = speak(p, council_at(24, claim, side), 30.)
    assert interpret(reply["text"], p.book.lexicon) == Statement("accuse", 3)
    assert p.initiative.log[-1]["reply"] == 1


@pytest.mark.parametrize("memory", MEMORIES)
def test_council_suspect_and_disputes_match_replaying_without_private_mail(memory):
    from random import Random
    from actor_vigil.social_memory import Receipt
    random = Random(81)
    for trial in range(8):
        original = Ledger(scene().watch, "proof", memory=memory)
        full = Ledger(scene().watch, "proof", memory=memory)
        separate = Ledger(scene().watch, "proof", memory=memory)
        for i in range(1, 81):
            if i == 50:
                for book in (original, full, separate):
                    book._reset_day(2)
            source = random.choice((2, 3, 4))
            mode = random.choice(("council", "whisper", "aside", "talk"))
            key = random.choice(("report", "accuse", "relay", "deny", "alibi", "change", "ask"))
            subject = source if key == "deny" else 0 if key == "ask" else random.choice((1, 2, 3, 4))
            if i == 75 and trial % 2:
                key = mode = "sight_rune"
                subject = source
            event = Receipt(i, original.day, float(i), mode, source, int(mode == "aside"), Statement(key, subject))
            original.turns.append(event)
            original._record(event)
            full._evidence(event)
            full._estimate()
            if mode != "aside":
                separate._evidence(event)
                separate._estimate()
            expected = full.suspect() if full.suspect() == separate.suspect() else 0
            assert original.estimates == full.estimates and original.conflicts == full.conflicts
            assert original.council_suspect() == expected
            assert original.council_conflicts() == full.conflicts & separate.conflicts
            original.preview(Receipt(i + 1, original.day, i + .5, "aside", source, 1, Statement("report", 2)))
            assert original.council_suspect() == expected


def test_private_requests_do_not_fork_role_evidence_and_sight_can_end_a_private_deadlock():
    p = social.Perspective(clock=lambda: 30., memory="recent")
    work = said(2, "invite_kit", target=1, mode="aside")
    update(p, scene(work))
    b = p.book
    assert b._without_asides is None
    side = said(4, "report", 3, target=1, mode="aside")
    update(p, scene(work, side, seq=2))
    assert b.suspect() == 3 and not b.council_suspect()
    # A second private sender is not independent public support.
    lines = [work, side, said(2, "report", 3, target=1, mode="aside")]
    update(p, scene(*lines, seq=3))
    assert b.suspect() == 3 and not b.council_suspect()
    update(p, scene(*lines, said(3, "", mode="sight_rune"), seq=4))
    assert b.suspect() == b.council_suspect() == 3


def test_an_older_private_subject_is_not_disclosed_after_dialogue_rollover():
    from actor_vigil.social_memory import Receipt
    b = Ledger(scene().watch, "long", memory="recent")
    for i in range(1, 65):
        r = (Receipt(i, 1, i, "aside", 2, 1, Statement("report", 3)) if i == 1 else
             Receipt(i, 1, i, "talk", 2, 0, Statement("ask")))
        b.turns.append(r)
        b._record(r)
    assert all(r.mode != "aside" for r in b.turns)
    assert b.suspect() == 3 and not b.council_suspect()
