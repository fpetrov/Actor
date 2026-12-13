"""Accepted rooms bind settings and private logs without publishing either transcript."""
import asyncio
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_checks as gate


def test_recheck_each_finished_case_even_on_resume_and_reject_changed_code(tmp_path, monkeypatch):
    cases = {"start": gate.CONTROLS["start"]}
    monkeypatch.setitem(gate.GROUPS, "controls", cases)
    version = {"assembly": "a"*64, "executable": "b"*64}
    monkeypatch.setattr(gate.vigil_study, "identify", lambda _: version.copy())
    root = tmp_path / "private"
    launches = []

    async def play(argv):
        launches.append(argv)
        folder = Path(argv[argv.index("--output") + 1])
        folder.mkdir()
        (folder / "secret-code.log").write_text("VIGIL_STUDY seeded-v1\nVIGIL_CHANNELS 7\nPrivateOnly\n")
        for n in range(4):
            (folder / f"seat-{n+1}.log").write_text("PrivateOnly\n")
        gate.files.save(folder / "summary.json", dict(schema="vigil.smoke.v1", players=4, seed=652,
            channels="personal", private_roles=True, empty_start=True, expected_rejections=3,
            observed_motion=54, expiry_drift=0.2, other="PrivateOnly"))

    monkeypatch.setattr(gate.vigil_room, "main", play)
    def resume():
        asyncio.run(gate.run(root, "controls", Path("game"), ["start"], None))

    resume()
    resume()
    assert len(launches) == 1
    output = tmp_path / "scores"
    gate.score(root, "controls", Path("game"), output)
    gate.files.verify(output)
    for path in output.iterdir():
        assert all(label not in path.read_text() for label in ["secret-code", "PrivateOnly", str(tmp_path)])
    assert gate.files.read_json(output / "report.json")["checks"]["start"]["empty_start"]
    version["assembly"] = "c"*64
    with pytest.raises(ValueError):
        resume()
    version["assembly"] = "a"*64
    guest = root / "start" / "seat-2.log"
    guest.write_text("Changed but still no errors\n")
    with pytest.raises(ValueError):
        resume()
    guest.write_text("SomethingException: Failed\n")
    with pytest.raises(ValueError):
        gate.score(root, "controls", Path("game"), tmp_path / "repeat")
    assert not (tmp_path / "repeat").exists()
    assert len(launches) == 1


def test_control_requires_full_burst_private_pair_and_missing_listener():
    c = gate.CONTROLS["full"]
    good = dict(schema="vigil.speech.v1", seed=c.seed, channels=c.channels, players=8, passed=True,
                burst_deliveries=64, burst_ms=148., personal=2, overheard=6, away_pixels=300, warning_received=7)
    assert gate.assess(c, good, {})["burst_deliveries"] == 64
    for updated in [dict(passed=False), dict(burst_deliveries=63), dict(personal=3), dict(overheard=7),
                    dict(warning_received=8), dict(away_pixels=118), dict(channels="local"), dict(burst_ms="text")]:
        with pytest.raises(ValueError):
            gate.assess(c, {**good, **updated}, {})


def test_private_opinion_stays_separate_from_the_official_vote():
    c = gate.CONTROLS["discretion"]
    row = dict(schema="vigil.discretion.v1", seed=c.seed, channels=c.channels, players=4, passed=True,
               private_copies=2, public_answers=1, public_statements=2, journals=4, named=0, own_vote=True)
    exported = gate.assess(c, dict(row, private_text="hidden"), {})
    assert exported == dict(private_copies=2, public_answers=1, public_statements=2, journals=4,
                            named=0, own_vote=True)
    for change in (dict(channels="both"), dict(public_answers=True), dict(public_answers=0),
                   dict(private_copies=3), dict(journals=3), dict(public_statements=5),
                   dict(public_statements=0), dict(named=1), dict(own_vote=False), dict(own_vote=1)):
        with pytest.raises(ValueError):
            gate.assess(c, {**row, **change}, {})


@pytest.mark.parametrize("options", [[], ["--seats", "4"], ["--channels", "personal"],
                                    ["--seats", "4", "--channels", "both"]])
def test_private_exercise_rejects_unsupported_channels_and_sizes_before_launch(tmp_path, options):
    path = tmp_path / "unused"
    with pytest.raises(SystemExit) as exc:
        asyncio.run(gate.vigil_room.main(["--player", "unused", "--scenario", "discretion",
                                         "--output", str(path), *options]))
    assert exc.value.code == 2 and not path.exists()


def test_reason_needs_the_earlier_opinion_two_questions_one_answer_and_an_independent_vote():
    c = gate.CONTROLS["reasons"]
    expected = dict(witnesses=2, questions=2, explanations=1, journals=4, answer_left=34.4, own_vote=True)
    data = dict(schema="vigil.reasons.v1", seed=c.seed, players=4, channels="meeting", passed=True,
                question_text="private", **expected)
    assert gate.assess(c, data, {}) == expected
    for changed in (dict(witnesses=1), dict(questions=1), dict(explanations=True), dict(explanations=2),
                    dict(journals=3), dict(own_vote=1), dict(own_vote=False), dict(answer_left=36),
                    dict(answer_left=17), dict(answer_left=float("nan")), dict(channels="personal")):
        with pytest.raises(ValueError):
            gate.assess(c, {**data, **changed}, {})


@pytest.mark.parametrize("options", [[], ["--seats", "4", "--channels", "personal"],
                                    ["--seats", "3", "--channels", "meeting"]])
def test_explanation_needs_a_four_player_public_meeting(tmp_path, options):
    path = tmp_path / "unused"
    with pytest.raises(SystemExit) as exc:
        asyncio.run(gate.vigil_room.main(["--player", "unused", "--scenario", "reasons",
                                         "--output", str(path), *options]))
    assert exc.value.code == 2 and not path.exists()


@pytest.mark.parametrize("name", ["council", "quiet"])
def test_council_requires_readback_after_close_and_after_a_public_statement(name):
    c = gate.CONTROLS[name]
    receipts = dict(navigate=1, ring=1, vote=c.seats, consult=5)
    times = dict(discussion=60, voting=18)
    if name == "council":
        receipts.update(consult=7, speak=4)
        times.update(defence_left=4.1, agent_statements=4, answer_left=38.5, opinion_left=21.4)
    row = dict(schema="vigil.exercise.v1", scenario=c.scenario, players=c.seats, passed=True,
               seed=c.seed, channels=c.channels, confirmed=receipts, **times)
    assert gate.assess(c, row, {}) == dict(confirmed=receipts, **times)
    for changed in (dict(discussion=23), dict(voting=60), dict(defence_left=0), dict(defence_left=5.1),
                    dict(answer_left=23), dict(answer_left=40), dict(agent_statements=1), dict(agent_statements=2),
                    dict(opinion_left=22.1), dict(opinion_left=6), dict(opinion_left=True),
                    dict(agent_statements=0), dict(agent_statements=5), dict(agent_statements=2.5)):
        with pytest.raises(ValueError):
            gate.assess(c, dict(row, **changed), {})
    for changed in (dict(consult=receipts["consult"] - 1), dict(speak=0), dict(vote=1)):
        with pytest.raises(ValueError):
            gate.assess(c, dict(row, confirmed={**receipts, **changed}), {})


def test_macro_requires_progress_in_every_guest_and_keeps_only_counts():
    from actor_autonomy import Update
    from dataclasses import replace

    c = gate.CONTROLS["jobs"]
    verify = gate.vigil_room.progress_counts
    events = tuple(Update(i, 7, event, 0, "", .1, p) for i, (event, p) in enumerate([
        ("queued", None), ("dispatch", None), ("progress", .7), ("rejected", None),
        ("dispatch", None), ("progress", .2), ("progress", 1.), ("confirmed", None)], 1))
    assert verify(events) == dict(progress_steps=1, progress_reports=3, signals=8)
    for i, change in [(0, dict(progress=.1)), (1, dict(event="waiting")), (3, dict(sequence=7)),
                      (5, dict(step=1)), (6, dict(progress=.2)), (6, dict(progress=float("nan")))]:
        with pytest.raises(RuntimeError):
            verify([*events[:i], replace(events[i], **change), *events[i+1:]])
    a = dict(recipe="vigil.provision", status="succeeded", confirmed=3, elapsed=2., **verify(events))
    row = dict(schema="vigil.macro.v1", players=c.seats, passed=True, seed=c.seed, channels=c.channels,
               attempts=[a.copy() for _ in range(c.seats)])
    assert gate.assess(c, row, {})["progress_reports"] == c.seats * 3
    for delta in (dict(progress_steps=0), dict(progress_steps=4), dict(progress_reports=8), dict(signals=True)):
        row["attempts"][-1] = dict(a, **delta)
        with pytest.raises(ValueError):
            gate.assess(c, row, {})


def test_competing_calls_require_one_receipt_without_resuming_any_cancelled_job():
    c = gate.CONTROLS["callers"]
    good = dict(schema="vigil.callers.v1", players=4, channels="personal", seed=677,
                attempts=3, credits=1, owners=1, confirmed_jobs=0, observed=4, passed=True)
    data = gate.assess(c, dict(good, private_owner=3), {})
    assert data == dict(attempts=3, credits=1, owners=1, confirmed_jobs=0, observed=4)
    for change in (dict(attempts=2), dict(credits=2), dict(owners=0), dict(confirmed_jobs=1),
                   dict(credits=True), dict(observed=3), dict(passed=False)):
        with pytest.raises(ValueError):
            gate.assess(c, {**good, **change}, {})


def test_keep_proposal_sources_and_timing_but_drop_extra_text_or_key():
    c = gate.BRAINS["hybrid"]
    profile = {"hybrid": "4"*64}
    wall = dict.fromkeys(("waiting", "suspended", "restart", "decision", "command", "read_only",
                          "episode_other", "between"), 1.)
    good = dict(schema="vigil.participation.v1", passed=True, players=4, channels=c.channels, seed=c.seed,
                brain=c.brain, terminal=4, timed_players=4, winner="village", reasons={"watch_result": 4},
                elapsed=2., decisions=16, wall_person_seconds=wall, parallel_person_seconds=dict(continuation=0.,
                reaction=2.), completed_with_commands={"PrivateOnly": 3}, actorctl="completed", cleanup=True,
                strategies={profile["hybrid"]: 4}, proposals=dict(q=3, ensemble=5, PrivateOnly=29))
    data = gate.assess(c, good, profile)
    assert "PrivateOnly" not in str(data)
    assert data["proposals"] == {"q": 3, "ensemble": 5}
    visit = gate.BRAINS["visit"]
    for plans in (0, 1, 2):
        row = dict(good, seed=visit.seed, visit_plans=plans)
        assert gate.assess(visit, row, {"visit": "4"*64})["visit_plans"] == plans
    for bad in (True, -1, 17):
        with pytest.raises(ValueError):
            gate.assess(visit, dict(row, visit_plans=bad), {"visit": "4"*64})
    witness = gate.BRAINS["witness"]
    sample = dict(good, seed=witness.seed, proposals=dict(witness_considered=3, witness_suggested=1))
    assert gate.assess(witness, sample, {"witness": "4"*64})["proposals"] == sample["proposals"]
    for seen, proposed in ((4, 1), (2, 3), (-1, 0), (False, False), (1, .5)):
        with pytest.raises(ValueError):
            gate.assess(witness, dict(sample, proposals=dict(witness_considered=seen, witness_suggested=proposed)),
                        {"witness": "4"*64})
    listener = gate.BRAINS["listener"]
    sample = dict(good, seed=listener.seed, conversation_waits=5, proposals={})
    assert gate.assess(listener, sample, {"listener": "4"*64})["conversation_waits"] == 5
    for bad in (None, True, 0, 17, 2.5):
        with pytest.raises(ValueError):
            gate.assess(listener, dict(sample, conversation_waits=bad), {"listener": "4"*64})
    for updated in (dict(terminal=3), dict(cleanup=False), dict(strategies={"4"*64: 2}), dict(timed_players=2)):
        with pytest.raises(ValueError):
            gate.assess(c, {**good, **updated}, profile)
    opening = gate.BRAINS["morning"]
    sample = dict(good, seed=opening.seed, proposals={})
    for decisions in (dict(provision=1), dict(provision=3)):
        row = dict(sample, opening_choices=decisions)
        assert gate.assess(opening, row, {"morning": "4"*64})["opening_choices"] == decisions
    for bad in (None, {}, dict(provision=False), dict(provision=True), dict(provision=1.), dict(provision=-1),
                dict(attack=1), dict(order=1), dict(search=1, provision=2), dict(provision=4), dict(provision=0)):
        with pytest.raises(ValueError):
            gate.assess(opening, dict(sample, opening_choices=bad), {"morning": "4"*64})
    steward = gate.BRAINS["steward"]
    for decisions in (dict(order=1), dict(order=2, provision=1), dict(provision=1)):
        row = dict(sample, seed=steward.seed, opening_choices=decisions)
        assert gate.assess(steward, row, {"steward": "4"*64})["opening_choices"] == decisions
    for invalid in (None, {}, dict(order=1, provision=2), dict(order=False), dict(order=4), dict(search=1)):
        with pytest.raises(ValueError):
            gate.assess(steward, dict(sample, seed=steward.seed, opening_choices=invalid), {"steward": "4"*64})


def test_group_invariants_and_controller_invitations():
    assert len(gate.CASES) == sum(map(len, gate.GROUPS.values()))
    for name, case in gate.CASES.items():
        assert case.channels in gate.vigil_room.CHANNELS and 2 <= case.seats <= 8
        if case.profile:
            assert case.controls(gate.vigil_room.ROOT)[0] == "--model"
        elif case.lineup:
            assert case.scenario in ("watch", "human") and case.brain == "vigil-company"
            modes = case.controls(gate.vigil_room.ROOT)
            if case.lineup == "varied":
                assert modes == ["--varied"]
            else:
                assert modes[0] == "--lineup" and len(modes) == case.seats
                assert len({gate.strategy.load(p).sha256 for p in modes[1:]}) == 2
        else:
            assert case.controls(gate.vigil_room.ROOT) == []
        assert case.launcher == (case.scenario == "actorctl")


def test_uncontrolled_seat_never_counts_as_an_agent_or_a_voice():
    c = gate.PLAY["human"]
    wall = dict.fromkeys(("waiting", "suspended", "restart", "decision", "command", "read_only",
                          "episode_other", "between"), 1.)
    good = dict(schema="vigil.participation.v1", passed=True, players=3, seed=c.seed, channels=c.channels,
                brain=c.brain, terminal=3, timed_players=3, winner="village", reasons={"watch_result": 3},
                elapsed=17., decisions=18, wall_person_seconds=wall, parallel_person_seconds=dict(continuation=0.,
                reaction=3.), completed_with_commands={"vigil.navigate": 1},
                reactions=dict(attempts=2, completed=1, during_work=1, commands=2))
    data = gate.assess(c, good, {})
    assert data["agents"] == 3 and data["reactions"]["completed"] == 1 and c.seats == 4
    mixed = gate.PLAY["mixed"]
    ids = {"mixed": ["a"*64, "b"*64, "a"*64]}
    observed = dict(good, seed=mixed.seed, strategies={"a"*64: 2, "b"*64: 1})
    assert gate.assess(mixed, observed, ids)["different_strategies"] == 2
    with pytest.raises(ValueError):
        gate.assess(mixed, dict(observed, strategies={"b"*64: 3}), ids)
    for change in (dict(players=4), dict(terminal=4), dict(reactions={**good["reactions"], "completed": 0})):
        with pytest.raises(ValueError):
            gate.assess(c, {**good, **change}, {})


def test_shared_service_must_reconcile_each_private_reader_and_release_process():
    c = gate.SHARED["shared-human"]
    wall = dict.fromkeys(("waiting", "suspended", "restart", "decision", "command", "read_only",
                          "episode_other", "between"), 1.)
    usage = dict(requested=4, computed=3, accepted=1, abandoned=1, input_tokens=500, ready_ms=3210)
    model = dict(starts=1, served=2, ready=3, used=1, most_requests=2, sent=3, completed=3, tokens=500,
                 closed=True, failed=False)
    ok = dict(schema="vigil.participation.v1", passed=True, players=3, seed=c.seed, channels=c.channels,
              brain=c.brain, terminal=3, timed_players=3, winner="village", reasons={"watch_result": 3},
              elapsed=17., decisions=18, wall_person_seconds=wall, parallel_person_seconds=dict(continuation=0.,
              reaction=3.), completed_with_commands={"vigil.navigate": 1},
              reactions=dict(attempts=2, completed=1, during_work=1, commands=2),
              advised_players=3, shared_model=model, advice=usage)
    evidence = gate.assess(c, ok, {})
    assert evidence["agents"] == 3 and evidence["shared_model"] == model
    for update in (dict(starts=2), dict(ready=4), dict(served=1), dict(used=2), dict(most_requests=7),
                   dict(sent=2), dict(completed=4), dict(tokens=499), dict(closed=False), dict(failed=True)):
        with pytest.raises(ValueError):
            gate.assess(c, {**ok, "shared_model": {**model, **update}}, {})
    for change in (dict(advised_players=2), dict(advice={**usage, "abandoned": 0})):
        with pytest.raises(ValueError):
            gate.assess(c, {**ok, **change}, {})
