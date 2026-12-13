"""Boundary tests for the first council's elapsed time and owner-local replies."""
import pytest

from actor_research import council_time as study
from actor_vigil import social
from test_vigil_social import council_at, inquiry, said, scene, speak


def player(*speech, ref=1):
    return dict(ref=ref, council_clock=60, verdict=dict(ballot={}), speech=list(speech),
                events=[dict(number=1, day=1, phase="discussion", voice="council", revision=2, source=3)])


def choice(ms, kind="deny", reply=0, revision=3):
    return dict(day=1, discussion_ms=ms, duration_ms=60000, revision=revision, voice="council",
                phase="discussion", choice=kind, reply=reply, status="succeeded")


def test_measure_decision_before_the_receipt_and_leave_command_untouched():
    p = social.Perspective(clock=lambda: 30.)
    v = council_at(36.875, said(1, "accuse", 3, mode="council", age=6), inquiry("Лев, почему?"))
    words = speak(p, v, 30.)
    row, = p.initiative.log
    assert set(words) == {"text", "voice"} and row["discussion_ms"] == 23125
    assert row["duration_ms"] == 60000 and row["status"] == "proposed"
    data = dict(player(row), events=list(p.book.events))
    assert not any(study.counts([data]).values())
    row.update(status="succeeded")
    counts = study.counts([data])
    assert counts["late_replies"] == counts["late_reactions"] == counts["middle_lines"] == 1


def test_exclusive_bins_include_silent_watches_and_keep_speakers_unique():
    a = player(choice(0), choice(22999, revision=4), choice(23000, reply=1, revision=5),
               choice(47999, "accuse", 1, 6))
    b = player(choice(48000, "ready"), choice(60000, "report", 1, 4), ref=3)
    b["speech"].extend([dict(choice(0), day=2), dict(choice(60000, revision=5), status="failed")])
    assert study.counts([a, b, player(ref=2)]) == dict(
        clock_lines=6, early_lines=2, middle_lines=2, final_lines=2, late_speakers=2,
        late_replies=2, late_endorsements=1, late_reactions=1, late_caution=1, late_other=1)
    assert not any(study.counts([dict(player(), council_clock=None, verdict=dict(ballot=None))]).values())


def test_first_day_only_and_no_fallback_for_legacy_clients():
    clock = study.Clock()
    for v in (scene(), council_at(53, day=2)):
        clock.observe(v)
    assert clock.seen is None
    for length in (0, 23, 59.999, 61):
        with pytest.raises(ValueError, match="authority"):
            clock.observe(scene(phase="discussion", phase_duration_seconds=length))
    clock.observe(council_at(35))
    assert clock.seen == 60


@pytest.mark.parametrize("change", [
    lambda p: p.pop("council_clock"), lambda p: p.pop("verdict"), lambda p: p.update(council_clock=60.),
    lambda p: p.update(council_clock=None), lambda p: p["verdict"].update(ballot=None),
    lambda p: p["events"].append(p["events"][0]), lambda p: p["events"][0].update(number=True),
    lambda p: p["events"][0].update(voice="aside"), lambda p: p["events"][0].update(revision=4),
    lambda p: p["events"][0].update(day=2), lambda p: p["speech"][0].update(reply=2),
    lambda p: p["speech"][0].update(reply=True), lambda p: p["speech"][0].update(revision=False),
    lambda p: p["speech"][0].update(discussion_ms=60001), lambda p: p["speech"][0].update(discussion_ms=True),
    lambda p: p["speech"][0].update(duration_ms=23000), lambda p: p["speech"][0].update(phase="voting"),
    lambda p: p["speech"][0].update(voice="call"), lambda p: p["speech"].append(choice(23500)),
    lambda p: p["speech"].append(choice(22000, revision=4)),
])
def test_fail_closed_on_mixed_clocks_and_ambiguous_references(change):
    p = player(choice(23000, reply=1))
    change(p)
    with pytest.raises(ValueError):
        study.counts([p])


@pytest.mark.parametrize("seconds", [None, True, 23, 60.0])
def test_do_not_guess_an_unassigned_clock(seconds):
    with pytest.raises(ValueError):
        study.check_assignment([player()], seconds)


@pytest.mark.parametrize("source,phase,voice", [(1, "discussion", "council"), (3, "day", "talk"),
                                                 (3, "discussion", "sight_rune")])
def test_claims_about_oneself_or_outside_council_are_not_public_replies(source, phase, voice):
    p = player(choice(24000, "accuse", 1))
    p["events"][0].update(source=source, phase=phase, voice=voice)
    result = study.counts([p])
    assert result["late_replies"] == 0 and result["late_endorsements"] == 1
