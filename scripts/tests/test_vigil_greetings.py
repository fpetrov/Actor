"""Late first frames and the audience's independent opportunity to answer."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_greeting_check as check


@pytest.mark.parametrize("case", check.PROMPTS)
@pytest.mark.parametrize("seats", [4, 8])
def test_a_specific_addressee_retains_their_turn_and_stale_words_expire(case, seats):
    assert check.listen(seats, "everyone", 9, 2, case, target=seats - 1) == [[9, seats - 1]]
    assert check.listen(seats, "everyone", 31, 1, case) == []
    assert check.listen(seats, "everyone", 31, 2, case, target=1) == []


@pytest.mark.parametrize("pause", check.PAUSES)
def test_no_interruption_produces_the_same_single_response(pause):
    assert check.listen(4, pause, 0, 1) == [[2, 1]]


@pytest.mark.parametrize("bad", [dict(seats=2), dict(gap=-1), dict(gap=True), dict(delivery=0),
                                 dict(target=4), dict(pause="never"), dict(case="extra")])
def test_only_fixed_probe_inputs(bad):
    with pytest.raises(ValueError):
        check.listen(**{**dict(seats=4, pause="first", gap=1, delivery=1), **bad})


def examples():
    plan = check.plan("hello")
    return plan, {key: [[] for _ in plan["gap_ticks"]] for key, *_ in check.scenarios(plan)}


def test_count_the_whole_schedule_including_a_burst_or_silence():
    plan, rows = examples()
    rows["8-2-everyone"][6] = [[6, 1], [6, 2]]
    rows["4-1-first"][13] = [[7, 2]]
    assert check.totals(plan, rows) == dict(silent=370, multiple=1, single=1)


@pytest.mark.parametrize("row", [[[2, 1]], [[6, 1], [7, 1]], [[7, 2], [6, 1]], [[6, 4]], [[6, True]],
                                 [[31, 3]], [[6, 1, "extra"]], [[6]], "bad", {}, None])
def test_no_impossible_time_extra_field_or_duplicate_speaker(row):
    plan, rows = examples()
    rows["4-2-everyone"][6] = row
    with pytest.raises(ValueError):
        check.totals(plan, rows)


def test_cannot_drop_a_case_or_a_whole_schedule():
    plan, rows = examples()
    rows["4-2-everyone"].pop()
    with pytest.raises(ValueError):
        check.totals(plan, rows)
    del rows["4-2-everyone"]
    with pytest.raises(ValueError):
        check.totals(plan, rows)


@pytest.mark.parametrize("seats", [4, 8])
@pytest.mark.parametrize("case", check.PROMPTS)
@pytest.mark.parametrize("delivery", [1, 2])
def test_the_entire_group_wakes_together_and_can_wait_to_hear_the_next_person(seats, case, delivery):
    for gap in (5, 6, 9, 18, 27, 29, 30):
        replies = check.listen(seats, "everyone", gap, delivery, case)
        assert len(replies) == 1
        assert gap <= replies[0][0] <= min(30, gap + 3)


@pytest.mark.parametrize("gap", [6, 7, 8, 9, 31])
@pytest.mark.parametrize("pause", ["first", "resume"])
def test_tardy_first_neighbour_cannot_cut_in_when_the_second_is_already_due(gap, pause):
    assert check.listen(4, pause, gap, 2) == [[6, 2]]


@pytest.mark.parametrize("case", check.PROMPTS)
def test_spawn_introductions_cannot_consume_the_only_remaining_turn(case, monkeypatch):
    normal = check.turns.scene

    def early(*args, **kwargs):
        view = normal(*args, **kwargs)
        view.watch.clock = .24
        return view

    monkeypatch.setattr(check.turns, "scene", early)
    # Resume on the guard tick and again on the first eligible tick.
    for gap in (9, 10):
        assert check.listen(4, "everyone", gap, 2, case) == [[10, 3]]
    for gap in (26, 27):
        assert check.listen(4, "everyone", gap, 2, case) == [[27, 1]]


@pytest.mark.parametrize("voice,target,called", [("talk", 0, 1), ("talk", 1, 0), ("whisper", 0, 0)])
def test_a_named_or_quiet_turn_keeps_the_original_delay(voice, target, called):
    from types import SimpleNamespace

    request = SimpleNamespace(number=1, speaker=4, target=target, called=called, intent="greeting",
                              day=1, mode=voice, when=2.)
    book = SimpleNamespace(day=1, me=1, others={2, 3, 4}, turns=[request])
    here = SimpleNamespace(x=42, y=52)
    peers = [SimpleNamespace(ref=v, at=here, wounded=False) for v in (2, 3, 4)]
    view = SimpleNamespace(person=lambda _: peers[-1], nearby=SimpleNamespace(people=peers))
    assert check.neighbours.reply_turn(book, view, request, 3.2)
    if voice == "whisper":
        request.mode = "talk"
        assert not check.neighbours.reply_turn(book, view, request, 3.2)
        request.intent = "invite_kit"
        assert check.neighbours.reply_turn(book, view, request, 3.2)


@pytest.mark.parametrize("fault", ["missing", "totals", "reader", "participants", "mode", "same", "extra"])
def test_paired_schedules_change_only_the_local_speech_rule(fault):
    import verify_research as lab

    names = ["vigil-greetings-before", "vigil-greetings", "vigil-greetings-narrow"]
    folders = {n: lab.DOCS / "results" / n for n in names}

    def read(file):
        return {n: lab.artifacts.read_json(p / (file + ".json")) for n, p in folders.items()}

    entries = lab.artifacts.read_json(lab.DOCS / "evidence.json")["archives"]
    configs, manifests, reports = read("config"), read("manifest"), read("report")
    params = entries, manifests, configs, reports
    lab.check_greetings(*params)
    name = names[1]
    if fault == "missing":
        configs.pop(name)
    if fault == "totals":
        reports[name]["totals"]["single"] += 1
    if fault == "reader":
        manifests[name]["source_sha256"]["vigil_group_turns"] = "4"*64
    if fault == "participants":
        configs[name]["seats"] = [4]
    if fault == "mode":
        entries[name]["status"] = "field"
    if fault == "same":
        manifests[name]["source_sha256"] = manifests[names[0]]["source_sha256"]
    if fault == "extra":
        reports[name]["answer_text"] = "unexpected"
    with pytest.raises(ValueError):
        lab.check_greetings(*params)
