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
