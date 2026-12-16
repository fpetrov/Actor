"""Public council counts and owner-local observations after a home game."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from actor_vigil import pb
from actor_vigil.play import BEAST, OBSERVATIONS, View

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_play_stats as stats


def turn(i, ref, kind="council", words="секретная фраза", day=1):
    return pb.Percept(number=i, person=ref, day=day, kind=kind, words=words)


def observation(seq, me, phase="discussion", rows=(), day=1, mobile=True):
    stamp = pb.Stamp(phase=phase, round=1, day=day, revision=seq)
    w = pb.WatchObservation(stamp=stamp, role="villager", players=3, can_move=mobile,
                            position=pb.Point(x=420, y=311))
    w.earshot.self = me
    for ref, name in ((2, "Лев"), (8, "Иней"), (5, "Марта")):
        w.earshot.participants.add(ref=ref, name=name)
    w.earshot.recent.extend(rows)
    return View(seq, w, pb.WorkObservation(stamp=stamp), pb.NearbyObservation(stamp=stamp),
                pb.CouncilObservation(stamp=stamp))


def test_reconcile_actual_public_copies_and_ignore_private_rows(tmp_path):
    seats = [stats.Seat(), stats.Seat()]
    for seat, me, off in zip(seats, (5, 2), (1, 0)):
        rows = [turn(1, 8, "aside")] if off else []
        rows += [turn(i + off, ref) for i, ref in enumerate((8, 2, 8, 8, 5, 42, 2), 1)]
        seat.see(observation(1, me, rows=rows[:-1]), 1.)
        seat.see(observation(2, me, rows=rows), 2.)
        seat.see(observation(3, me, "voting", rows=rows), 3.)
    report = stats.summary(seats, True)
    assert report["councils"] == [dict(day=1, confirmed=True, human=3, agents=[1, 2], residents=1)]
    stats.save(tmp_path, report)
    path = tmp_path / "debrief.json"
    data = path.read_text()
    assert json.loads(data) == report
    for private in ("секретная", "Лев", "Иней", "420", "311", "villager", "aside"):
        assert private not in data
    stats.save(tmp_path, {"councils": []})
    assert path.read_text() == data


def test_gaps_and_dissent_never_label_an_observed_lower_bound_as_complete():
    seats = [stats.Seat(), stats.Seat()]
    for seat, me in zip(seats, (2, 5)):
        seat.see(observation(1, me, rows=[turn(2, 8)]), 1.)
        seat.see(observation(2, me, "voting"), 1.1)
    row, = stats.summary(seats, True)["councils"]
    assert not row["confirmed"] and row["human"] == 1
    for seat, me in zip(seats, (2, 5)):
        seat.see(observation(3, me, day=2, rows=[turn(3, me, day=2)]), 2.)
        seat.see(observation(4, me, "voting", day=2), 2.1)
    assert not stats.summary(seats, True)["councils"][1]["confirmed"]
    assert stats.summary(seats[:1], True)["councils"][0]["human"] is None


def test_only_local_rune_sights_and_corresponding_self_echoes_count():
    seat = stats.Seat()
    line = "Знаю, кто снял руну с алтаря. Это Иней."
    rows = [turn(1, 8, "sight_rune", ""), turn(2, 5, "talk", line), turn(3, 2, "whisper", line),
            turn(4, 2, "talk", line.replace("Иней", "Марта"))]
    seat.see(observation(1, 2, "day", rows), 1.)
    seat.see(observation(2, 2, rows=rows + [turn(5, 2, words=line)]), 2.)
    assert (seat.runes, seat.told, seat.outside) == (1, 2, 2)


def test_no_idle_time_across_long_gaps_forced_stops_or_moving_frames():
    seat = stats.Seat()
    for number, (now, mobile, x) in enumerate(((0., True, 0), (.2, True, 0), (.4, True, 4),
            (.6, False, 4), (.8, True, 4), (5., True, 4), (5.3, True, 4), (5.7, True, 4)), 1):
        v = observation(number, 2, "night", mobile=mobile)
        v.watch.position.x += x
        v.work.workshop.CopyFrom(v.watch.position)
        v.nearby.people.add(ref=BEAST, at=v.watch.position)
        seat.see(v, now)
    assert seat.close.counts() == seat.at_workshop.counts() == dict(observed_s=1.1, longest_still_s=.7)


@pytest.mark.parametrize("completed", [True, False])
async def test_only_finished_games_produce_stats_and_observers_leave(completed):
    class World:
        changed = asyncio.Condition()
        view = observation(1, 2, rows=[turn(1, 8)])
        def latest_entry(self, msg, *, capability_id):
            index = OBSERVATIONS.index((capability_id, msg))
            data = (self.view.watch, self.view.work, self.view.nearby, self.view.council)
            return SimpleNamespace(payload=data[index], sequence=self.view.sequence, received_at=1.)

    world = World()
    async def play():
        await asyncio.sleep(0)
        async with world.changed:
            world.view = observation(2, 2, "voting")
            world.changed.notify_all()
        await asyncio.sleep(0)
        return dict(passed=True) if completed else None

    result, report = await stats.observe([SimpleNamespace(world=world, closed=asyncio.Event())], True, play())
    assert bool(result) == bool(report) == completed
    if report:
        assert report["councils"][0]["agents"] == [0]
    assert not world.changed.locked()


def test_scripted_probe_uses_only_guest_echo_and_time_bounded_traveller_speech():
    import vigil_conversation_check as check

    text = check.PROMPTS[1][1]
    rows = [turn(1, 2), turn(2, 8, words=text), turn(3, 19), turn(4, 2, "aside"),
            turn(5, 5, words="Пока не буду называть имён."), turn(6, 8), turn(7, 2)]
    for row, age in zip(rows, (11., 10., 9., 8.5, 8., 6., .5)):
        row.age = age
    w = observation(1, 8, rows=rows).watch
    assert check.after_prompt(w, text) == [dict(delay_s=2., intent="caution")]
    with pytest.raises(ValueError):
        check.after_prompt(w, "нет такого эха")


def public_sample(seat, me, entries, *, extra=False, start=1):
    rows = [turn(1, me, "aside")] if extra else []
    for age, speaker, words, *rest in entries:
        row = turn(len(rows) + start, speaker, rest[0] if rest else "council", words)
        row.age = age
        row.target = rest[1] if len(rest) > 1 else 0
        rows.append(row)
    seat.see(observation(1, me, rows=rows), 4.)
    seat.see(observation(2, me, rows=rows), 4.1)
    seat.see(observation(3, me, "voting", rows=rows), 5.)


def test_only_the_next_public_traveller_turn_occupies_the_floor(tmp_path, capsys):
    entries = [(55, 8, "Давайте обсуждать"), (54, 42, "Что думаете?"),
               (53, 2, "секрет", "whisper"), (52, 5, "Давайте. Кто был у алтарей прямо перед звоном?"),
               (50, 2, "Ещё одна реплика"), (44, 8, "Что думаете?"), (35, 5, "Привет"),
               (31, 8, "Почему все молчат?"), (29, 8, "Что думаете?"),
               (19, 2, "Слишком поздно"), (15, 8, "Что думаете?", "council", 5),
               (12, 8, "Что думаете?", "talk"), (10, 8, "Лев, что думаешь?"),
               (2, 8, "Почему все молчат?")]
    seats = [stats.Seat(), stats.Seat()]
    for seat, me in zip(seats, (2, 5)):
        public_sample(seat, me, entries, extra=me == 5)
    report = stats.summary(seats, True)
    assert report["exchanges"] == [dict(day=1, confirmed=True, invitations=5, next_within_9s=2,
                                       reply_phrases=1, continued=1, quiet=1, unknown=1)]
    assert stats.summary(seats, True) == report
    stats.save(tmp_path, report)
    text = (tmp_path / "debrief.json").read_text()
    assert all(entry[2] not in text for entry in entries)
    assert "2 из 5" in capsys.readouterr().out


@pytest.mark.parametrize("end, age, expected", [
    ("discussion", 9., "unknown"), ("discussion", 9.1, "quiet"),
    ("voting", 12., "unknown"), ("discussion", None, "unknown")])
def test_only_uninterrupted_discussion_can_establish_silence(end, age, expected):
    seats = [stats.Seat(), stats.Seat()]
    for seat, me in zip(seats, (2, 5)):
        row = turn(1, 8, words="Что думаете?")
        seat.see(observation(1, me, rows=[row]), 0.)
        row.age = age or 0
        seat.see(observation(2, me, end, [row] if age is not None else []), 23.)
        seat.see(observation(3, me, "voting"), 25.)
    row, = stats.summary(seats, True)["exchanges"]
    assert row["confirmed"] and row["invitations"] == row[expected] == 1
    assert row["next_within_9s"] == 0


def test_no_exchange_counts_from_spectators_missing_or_disagreeing_ears():
    seats = [stats.Seat(), stats.Seat()]
    for seat, me in zip(seats, (2, 5)):
        public_sample(seat, me, [(12, 8, "Что думаете?"), (me, 5, "секрет")])
    report = stats.summary(seats, True)
    assert report["councils"][0]["confirmed"]
    assert report["exchanges"] == [dict(day=1, confirmed=False)]
    assert not stats.summary([], True)["exchanges"]
    assert not stats.summary(seats[:1], True)["exchanges"]
    third = stats.Seat()
    public_sample(third, 8, [(12, 8, "Что думаете?"), (2, 5, "секрет")])
    assert not stats.summary(seats + [third], False)["exchanges"]
    gapped = [stats.Seat(), stats.Seat()]
    for seat, me in zip(gapped, (2, 5)):
        public_sample(seat, me, [(12, 8, "Что думаете?")], start=2)
    assert stats.summary(gapped, True)["exchanges"] == [dict(day=1, confirmed=False)]


def street_line(i, ref, text, *, kind="talk", target=0, age=0., day=1):
    row = turn(i, ref, kind, text, day)
    row.target = target
    row.age = age
    return row


def utter(i, ref, intent, *, place="", target=8, **kwargs):
    from actor_vigil.dialogue import Statement, phrase
    words = phrase(Statement(intent, place=place), {})
    return street_line(i, ref, words, target=target, **kwargs)


def street_stats(*rows):
    seats = [stats.Seat(), stats.Seat()]
    for seat, me in zip(seats, (2, 5)):
        seat.see(observation(1, me, "day", rows), 1.)
        seat.see(observation(2, me, "day", rows), 1.1)
    return stats.summary(seats, True)


def test_street_counts_are_per_listener_with_no_global_recipient_guess():
    report = street_stats(
        street_line(1, 8, "Привет!", age=16), utter(2, 2, "hello", age=15),
        street_line(3, 8, "Куда идёшь?", age=13), utter(4, 5, "doing_trade", age=12),
        street_line(5, 8, "Лев, сходи за бинтом", age=10), utter(6, 2, "accept_kit", age=9),
        street_line(7, 8, "Давайте ходить вместе", age=6), utter(8, 2, "decline", age=5),
        utter(9, 5, "along", age=4), utter(10, 5, "along", age=3),
        street_line(11, 8, "Купи бинт", target=5, age=2), utter(12, 5, "ready", age=1))
    first, second = [seat["street"] for seat in report["agents"]]
    assert first == dict(heard=5, openings=2, answers=1, requests=2, accepted=1, declined=1, ready=0)
    assert second == dict(heard=5, openings=2, answers=1, requests=2, accepted=1, declined=0, ready=1)
    for secret in ("Марта", "Лев", "Иней", "Привет", "бинт"):
        assert secret not in json.dumps(report, ensure_ascii=False)


@pytest.mark.parametrize("reason", ["late", "wrong_day", "wrong_person", "wrong_place", "wrong_voice",
                                     "withdrawn", "unheard", "other_reply", "valid"])
def test_street_response_requires_a_recent_matching_echo_to_the_same_caller(reason):
    intro = street_line(1, 8, "Пойдём к мельнице?", age=6.01 if reason == "late" else 6,
                        target=2, kind="aside")
    rows = [] if reason == "unheard" else [intro]
    if reason == "withdrawn":
        rows.append(street_line(2, 8, "Разойдёмся", target=2, kind="aside", age=1))
    rows.append(utter(len(rows)+1, 2, "accept_meet" if reason != "other_reply" else "accept_order",
                      place="shop" if reason == "wrong_place" else "mill" if reason != "other_reply" else "",
                      target=5 if reason == "wrong_person" else 8, day=2 if reason == "wrong_day" else 1,
                      kind="talk" if reason == "wrong_voice" else "aside"))
    seat = stats.Seat()
    seat.see(observation(1, 2, "day", rows), 3.)
    bystander = stats.Seat()
    bystander.see(observation(1, 5, "day"), 3.)
    first, second = stats.summary([seat, bystander], True)["agents"]
    assert first["street"]["accepted"] == int(reason == "valid")
    assert not any(second["street"].values())
    assert stats.summary([seat], True)["agents"][0]["street"] is None
    third = stats.Seat()
    third.see(observation(1, 8, "day"), 3.)
    assert all(s["street"] is None for s in stats.summary([seat, bystander, third], False)["agents"])


async def test_failed_observer_never_relabels_an_automated_seat_as_the_human(monkeypatch):
    async def recorder(seat, session):
        if session == "bad":
            raise RuntimeError("Unrecoverable observation")
        seat.see(observation(1, session), .1)

    async def play():
        await asyncio.sleep(0)
        return {"passed": True}

    monkeypatch.setattr(stats.Seat, "listen", recorder)
    result, report = await stats.observe([2, "bad"], True, play())
    assert result["passed"] and report is None


def test_rehearsal_requires_consistent_ears_and_distinguishes_a_named_request():
    import vigil_street_check as check
    seats = [stats.Seat() for _ in range(3)]
    rows = [street_line(1, 8, "Марта, пойдём вместе?", age=1), utter(2, 5, "along")]
    for seat, me in zip(seats, (2, 5, 7)):
        view = observation(1, me, "day", rows)
        view.watch.earshot.participants.add(ref=7, name="Дан")
        seat.see(view, 1.)
    assert check.check_counts("named", seats) == {"accepted": 1, "answers": 0}
    with pytest.raises(RuntimeError, match="commitments"):
        check.check_counts("detour", seats)
    with pytest.raises(RuntimeError, match="listeners"):
        check.check_counts("named", seats[:2])
    seats[-1].gaps.add(1)
    with pytest.raises(RuntimeError, match="incomplete"):
        check.check_counts("named", seats)


@pytest.mark.parametrize("case,intent", [("short", "decline"), ("packed", "ready"), ("kit", "accept_kit")])
def test_supplies_rehearsal_counts_the_actual_answer_and_rejects_another(case, intent):
    import vigil_street_check as check
    seats = [stats.Seat() for _ in range(3)]
    line = "Марта, " + check.OFFERS["kit"][0]
    rows = [street_line(1, 8, line, age=1), utter(2, 5, intent)]
    for seat, me in zip(seats, (5, 2, 7)):
        view = observation(1, me, "day", rows)
        view.watch.earshot.participants.add(ref=7, name="Дан")
        seat.see(view, 1.)
    assert check.check_counts(case, seats, first=True) == dict(
        accepted=int(case == "kit"), answers=0, ready=int(case == "packed"), declined=int(case == "short"))
    with pytest.raises(RuntimeError):
        check.check_counts("short" if case != "short" else "packed", seats, first=True)


def follow_view(i, intent, *, moved=0, leader=0, current=(), phase="day", day=1, age=0., has_kit=False,
                coins=3, orders=0, altar=False, bell=False, at_mill=False, hidden=False):
    from actor_vigil.dialogue import MILL
    invite = {
        "along": "Давайте вместе ходить", "accept_meet": "Пойдём вместе к мельнице?",
        "accept_kit": "Сходите за повязкой", "accept_order": "Помогите с заказами",
        "accept_bell": "Можете созвать сход?", "accept_watch": "Проверьте алтари",
    }[intent]
    rows = [street_line(1, 8, invite, age=age + .75),
            utter(2, 2, intent, age=age, place="mill" if intent == "accept_meet" else "")]
    v = observation(i, 2, phase, [*rows, *current], day)
    if bell:
        v.council.self = 2
        v.council.called_by_self = True
    if not hidden:
        v.nearby.people.add(ref=8, at=pb.Point(x=v.watch.position.x + leader + 5, y=v.watch.position.y))
    v.watch.position.x += moved
    if at_mill:
        v.watch.position.x, v.watch.position.y = MILL
    if altar:
        v.nearby.sites.add(kind="rune", at=v.watch.position)
    v.work.order.completed_today = orders
    v.watch.coins = coins
    if has_kit:
        v.watch.inventory.add(item="Bandage", count=1)
    return v


@pytest.mark.parametrize("intent,proof,field", [
    ("along", dict(moved=57, leader=93), "walked"),
    ("accept_meet", dict(at_mill=True), "at_place"),
    ("accept_kit", dict(has_kit=True, coins=0), "bandage"),
    ("accept_order", dict(orders=1), "order"),
    ("accept_bell", dict(phase="discussion", bell=True), "bell"),
    ("accept_watch", dict(altar=True), "altar"),
])
def test_one_observation_for_each_accepted_human_request(intent, proof, field):
    seat = stats.Seat()
    seat.see(follow_view(1, intent), 1.)
    assert seat.counts(8)["street"]["accepted"] == 1
    assert not any(seat.counts(8)["after_accepting"].values())
    for i in range(2, 5):
        seat.see(follow_view(i, intent, age=i/5, **proof), i)
    row = seat.counts(8)["after_accepting"]
    assert row[field] == sum(row.values()) == 1
    assert not any(seat.counts(5)["after_accepting"].values())
    assert seat.counts(None)["after_accepting"] is None


@pytest.mark.parametrize("intent,initial,change", [
    ("along", {}, dict(moved=60)),
    ("along", {}, dict(leader=48)),
    ("along", {}, dict(moved=40, leader=120)),
    ("along", {}, dict(moved=40, leader=70, hidden=True)),
    ("along", {}, dict(moved=40, leader=70, age=12.1)),
    ("along", {}, dict(moved=40, leader=70, current=[street_line(3, 8, "Разойдёмся")])),
    ("accept_meet", dict(at_mill=True), dict(at_mill=True)),
    ("accept_meet", {}, dict(at_mill=True, age=14)),
    ("accept_meet", {}, dict(at_mill=True, current=[street_line(3, 8, "Дальше я сам")])),
    ("accept_kit", dict(has_kit=True), dict(has_kit=True, coins=0)),
    ("accept_kit", {}, dict(has_kit=True, coins=1)),
    ("accept_kit", {}, dict(coins=0)),
    ("accept_kit", {}, dict(has_kit=True, coins=0, day=2)),
    ("accept_kit", {}, dict(has_kit=True, coins=0, current=[utter(3, 2, "accept_bell", target=5)])),
    ("accept_kit", {}, dict(has_kit=True, coins=0, current=[street_line(4, 8, "Привет")])),
    ("accept_order", dict(orders=1), dict(orders=1)),
    ("accept_order", dict(age=.9), dict(orders=1, age=3)),
    ("accept_bell", {}, dict(phase="discussion")),
    ("accept_bell", {}, dict(bell=True)),
    ("accept_watch", dict(altar=True), dict(altar=True)),
])
def test_other_actions_existing_items_and_departures_do_not_verify_a_promise(intent, initial, change):
    seat = stats.Seat()
    seat.see(follow_view(1, intent, **initial), 1.)
    seat.see(follow_view(2, intent, **change), 1.3)
    assert not any(seat.counts(8)["after_accepting"].values())


def test_human_gets_local_outcomes_without_names_and_no_human_means_no_inference(tmp_path, capsys):
    me, other = stats.Seat(), stats.Seat()
    me.see(follow_view(1, "along"), 1.)
    me.see(follow_view(2, "along", age=.24, moved=30, leader=70), 1.24)
    other.see(observation(1, 5, "day"), 1.)
    assert stats.summary([me], True)["agents"][0]["after_accepting"] is None
    report = stats.summary([me, other], True)
    stats.save(tmp_path, report)
    out = capsys.readouterr().out
    assert "агент 1 прошёл рядом ×1" in out and "Агент 2" not in out
    for label in ("Иней", "Лев", "Марта", "вместе ходить", "villager", "420", "311"):
        assert label not in out + (tmp_path / "debrief.json").read_text()


def test_rehearsal_requires_the_same_outcome_with_no_other_confirmed_actions():
    import vigil_street_check as check
    seat = stats.Seat()
    seat.see(follow_view(1, "along"), 1.)
    seat.see(follow_view(2, "along", moved=45, leader=60, age=.22), 1.22)
    row = seat.counts(8)
    assert check.action_count("walk", [row]) == ["walked"]
    assert check.action_count("hello", [seat.counts(5)]) == []
    for case, rows in (("walk", []), ("walk", [row, row]), ("kit", [row]), ("cancel", [row])):
        with pytest.raises(RuntimeError):
            check.action_count(case, rows)


@pytest.mark.parametrize("prompt,response,match", [
    ("Кто где был?", "Если про сегодня, то у лавки.", 1),
    ("Кто где был?", "Давайте. Кто был у алтарей прямо перед звоном?", 0),
    ("Давайте обсудим", "Если про сегодня, то у лавки.", 0),
    ("Что думаете?", "Не хочу гадать. Мне интересно, кто проходил мимо рун.", 1),
])
def test_hearing_a_stop_is_only_an_answer_to_a_where_question(prompt, response, match):
    seats = [stats.Seat(), stats.Seat()]
    for seat, me in zip(seats, (2, 5)):
        public_sample(seat, me, [(55, 8, prompt), (53, 5, response)])
    flow, = stats.summary(seats, True)["exchanges"]
    assert flow["confirmed"] and flow["next_within_9s"] == 1
    assert flow["reply_phrases"] == match

def handover(i, *, stock=2, age=.12, gap=7, pile=None, phase="day", ask="Дай бинт", target=2,
             voice="talk", answer="whisper", reply="lay", delay=.6, more=()):
    rows = [street_line(1, 8, ask, target=target, kind=voice, age=age + delay),
            utter(2, 2, reply, kind=answer, age=age), *more]
    v = observation(i, 2, phase, rows)
    v.watch.inventory.add(slot=1, count=stock, item="Bandage")
    v.watch.available.append(pb.ACTION_KIND_DROP)
    v.nearby.people.add(ref=8, at=pb.Point(x=v.watch.position.x+gap, y=v.watch.position.y))
    if pile is not None:
        name, count, dx = pile
        v.nearby.sites.add(kind="pickup", item=name, quantity=count,
                           at=pb.Point(x=v.watch.position.x+dx, y=v.watch.position.y))
    return v


@pytest.mark.parametrize("phase", ["day", "night"])
@pytest.mark.parametrize("voice,reply", [("talk", "whisper"), ("whisper", "aside"), ("aside", "aside")])
def test_debrief_counts_the_donors_observed_drop_once_and_only_after_both_updates(phase, voice, reply):
    seat = stats.Seat()
    for i, changes in enumerate(({}, {"stock": 1}, {"stock": 1, "pile": ("Bandage", 1, 14)},
                                 {"stock": 1, "pile": ("Bandage", 1, 14)}), 1):
        seat.see(handover(i, age=i / 10, phase=phase, voice=voice, answer=reply, **changes), i / 10)
        counts = seat.counts(8)
        assert counts["street"]["requests"] == counts["street"]["accepted"] == 1
        assert counts["after_accepting"]["laid"] == int(i >= 3)
        assert sum(counts["after_accepting"].values()) == int(i >= 3)
    assert seat.counts(5)["after_accepting"]["laid"] == 0
    assert not any(w in json.dumps(counts, ensure_ascii=False) for w in ("Дай", "Иней", "Лев", "Bandage"))


@pytest.mark.parametrize("changes", [
    dict(target=0), dict(target=5), dict(voice="aside", answer="talk"), dict(ask="Не дай бинт"),
    dict(ask="Купи бинт"), dict(delay=3.1), dict(ask="Марта, дай бинт"), dict(reply="ready"),
])
def test_ordinary_chatter_and_unconfirmed_stock_promises_do_not_count_as_a_gift(changes):
    seat = stats.Seat()
    seat.see(handover(1, **changes), .1)
    seat.see(handover(2, age=.4, stock=1, pile=("Bandage", 1, 7), **changes), .4)
    counts = seat.counts(8)
    assert not counts["street"]["accepted"] and not counts["after_accepting"]["laid"]


def test_a_refusal_does_not_count_a_bandage_on_the_ground_as_a_donation():
    seat = stats.Seat()
    seat.see(handover(1, stock=1, reply="no_spare"), .1)
    seat.see(handover(2, stock=0, reply="no_spare", pile=("Bandage", 1, 9)), .3)
    count = seat.counts(8)
    assert count["street"]["requests"] == count["street"]["declined"] == 1
    assert not any(count["after_accepting"].values())


@pytest.mark.parametrize("before,after", [
    (dict(stock=1), {}), (dict(pile=("Oil", 1, 7)), {}), (dict(gap=43), {}),
    ({}, dict(stock=2)), ({}, dict(stock=0)), ({}, dict(pile=None)), ({}, dict(gap=63)),
    ({}, dict(pile=("Oil", 1, 7))), ({}, dict(pile=("Bandage", 2, 7))), ({}, dict(pile=("Bandage", 1, 19))),
    ({}, dict(age=4.1)), ({}, dict(phase="discussion")),
    ({}, dict(more=[street_line(3, 8, "Стой!", target=2, age=.1)])),
])
def test_a_promise_alone_is_insufficient_to_confirm_a_drop(before, after):
    seat = stats.Seat()
    seat.see(handover(1, **before), .12)
    seat.see(handover(2, **{"stock": 1, "pile": ("Bandage", 1, 10), "age": .4, **after}), .4)
    counts = seat.counts(8)
    assert counts["street"]["accepted"] == 1
    assert not any(counts["after_accepting"].values())



def test_council_timeline_stores_relative_times_without_chat_text():
    seats = [stats.Seat(), stats.Seat()]
    for seat, ref in zip(seats, (2, 5)):
        rows = [turn(1, 8, words="кто у нас там под подозрением"), turn(2, 2)]
        rows[0].age = 2.5
        rows[1].age = 1.
        view = observation(1, ref, rows=rows)
        view.watch.phase_duration_seconds = 120
        view.watch.phase_seconds_left = 50
        seat.see(view, 75.)
        seat.see(observation(2, ref, "voting", rows), 130.)
    report = stats.summary(seats, True)
    assert report["council_timeline"] == [dict(day=1, turns=[
        dict(speaker="human", at_s=67.5),
        dict(speaker="agent", agent=1, at_s=69.),
    ])]
    assert "под подозрением" not in json.dumps(report, ensure_ascii=False)


async def test_verified_monster_win_is_kept_in_debrief(monkeypatch):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def listening(_sessions):
        yield [stats.Seat()]

    async def completed():
        return {"passed": True, "winner": "monster", "elapsed": 113.5,
                "result_text": "В деревне не осталось мирных жителей"}

    monkeypatch.setattr(stats, "listening", listening)
    _, report = await stats.observe([], True, completed())
    assert report["outcome"] == {"winner": "monster", "elapsed_s": 113.5,
                                 "reason": "В деревне не осталось мирных жителей"}
