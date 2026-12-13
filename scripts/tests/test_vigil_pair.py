"""An operator can prepare or score without launching a window or naming a player."""
import asyncio
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_pair as trial


def debrief():
    return dict(schema="vigil.local-debrief.v1", agents=[{}] * 3,
                councils=[dict(day=1, confirmed=True, human=3, agents=[1, 2, 1])])


@pytest.fixture
def coordinator(tmp_path, monkeypatch):
    client = tmp_path / "Vigil"
    client.write_bytes(b"binary")
    assembly = tmp_path / "Vigil_Data/Managed/Assembly-CSharp.dll"
    assembly.parent.mkdir(parents=True)
    assembly.write_bytes(b"assembly")
    monkeypatch.setattr(trial.vigil_checks, "check_runtime", lambda *args, **kwargs: None)
    monkeypatch.setattr(trial.vigil_matrix, "source", lambda: "4"*64)
    monkeypatch.setattr(trial.play_vigil, "resolve_client", lambda profile: (client, None))
    calls = []

    async def mock(args):
        assert args.window.mute and args.window.human == "Иней" and not args.watch
        assert args.seats == 4 and not args.local and not args.model
        calls.append((args.role, [p.sha256 for p in args.lineup]))
        args.output.mkdir()
        trial.files.save(args.output / "debrief.json", debrief())
        print("secret-console-marker")
        return dict(passed=True)

    monkeypatch.setattr(trial.play_vigil, "run", mock)

    def start(slot=0, name="test", seed=71, role="werewolf"):
        path = tmp_path / name
        trial.prepare(path, seed, slot, role)
        return path
    return start, calls, assembly


def round_trip(root, n, ratings):
    trial.main(["play", str(root), str(n)])
    vote = ["--scores", *map(str, ratings)] if ratings else ["--skip"]
    trial.main(["rate", str(root), str(n), *vote])


@pytest.mark.parametrize("seed", [0, 71, 2**31-1])
def test_balanced_order_uses_each_condition_once_in_two_neighbouring_slots(seed):
    for i in range(0, 256, 2):
        first, second = trial.order(seed, i), trial.order(seed, i+1)
        assert {first, second} == {0, 1}
        assert trial.order(seed, i) == first


@pytest.mark.parametrize("bad", [-1, 2**31, 1., False, None, "other"])
def test_no_naming_or_out_of_bounds_assignments(bad):
    with pytest.raises(ValueError):
        trial.order(11, bad)
    with pytest.raises(ValueError):
        trial.order(bad, 0)


def test_counterbalancing_and_within_person_ties(coordinator, capsys):
    start, calls, _ = coordinator
    roots = [start(i, f"private{i}", role="vampire") for i in range(2)]
    assert not calls
    for root in roots:
        round_trip(root, 1, [5, 3, 4])
        round_trip(root, 2, [2, 3, 5])
    controls, active = trial.plan(roots[0])["profiles"]
    assert len(calls) == 4 and all(role == "vampire" for role, _ in calls)
    assert calls[0] == calls[3] and calls[1] == calls[2]
    assert sorted(x for _, x in calls[:2]) == sorted([controls, active]) and controls != active
    assert "secret-console-marker" not in capsys.readouterr().out
    trial.main(["score", *map(str, roots)])
    data = json.loads(capsys.readouterr().out)
    assert data["pairs"] == data["included"] == 2 and not data["skipped"]
    assert data["shown_first"] == dict(control=1, follow_up=1)
    assert data["higher"]["space"] == dict(control=0, tie=2, follow_up=0)
    assert data["higher"]["natural"] == data["higher"]["on_topic"] == dict(control=1, tie=0, follow_up=1)
    assert all(s not in str(data) for s in ("private", "vampire", "Иней", "debrief", "seed", "slot"))
    with pytest.raises(ValueError):
        trial.score([roots[0], roots[0]])


@pytest.mark.parametrize("slot", [0, 1])
def test_link_the_votes_to_the_actual_lineup_independently_of_order(coordinator, slot):
    start, calls, _ = coordinator
    root = start(slot)
    plan = trial.plan(root)
    for n in [1, 2]:
        active = (trial.order(plan["seed"], slot) + n - 1) % 2
        round_trip(root, n, [5, 2, 3] if active else [4, 4, 3])
        assert calls[-1] == ("werewolf", plan["profiles"][active])
    result = trial.score([root])["higher"]
    assert result["natural"]["follow_up"] == result["space"]["control"] == result["on_topic"]["tie"] == 1


def test_require_a_decision_and_an_unchanged_game_before_a_second_watch(coordinator):
    start, calls, assembly = coordinator
    root = start()
    with pytest.raises(OSError):
        asyncio.run(trial.play(root, 2))
    assert not calls
    asyncio.run(trial.play(root, 1))
    with pytest.raises(OSError):
        asyncio.run(trial.play(root, 2))
    trial.main(["rate", str(root), "1", "--skip"])
    with pytest.raises(SystemExit):
        trial.main(["rate", str(root), "1", "--scores", "1", "2", "3"])
    with pytest.raises(ValueError):
        asyncio.run(trial.play(root, 1))
    assembly.write_bytes(b"changed")
    with pytest.raises(ValueError):
        asyncio.run(trial.play(root, 2))
    assert len(calls) == 1


@pytest.mark.parametrize("scores", [[1, 5], [True, 2, 4], [-1, 2, 5], [1, 5, 6], [0, 1, 2], ["word"]*3])
def test_no_invalid_or_unstructured_ratings(coordinator, scores):
    start, _, _ = coordinator
    root = start()
    asyncio.run(trial.play(root, 1))
    with pytest.raises(ValueError):
        trial.rating(root, 1, trial.plan(root), scores)


def test_missing_or_partial_first_council_is_an_abstention_and_cannot_count_as_zero(coordinator):
    start, _, _ = coordinator
    root = start()
    config = trial.plan(root)
    (root / "round-1").mkdir()
    trial.files.save(root / "round-1/debrief.json", dict(debrief(), councils=[]))
    trial.files.save(root / "receipt-1.json", trial.receipt(root, 1, config))
    with pytest.raises(ValueError):
        trial.rating(root, 1, config, [5, 5, 5])
    trial.main(["rate", str(root), "1", "--skip"])
    round_trip(root, 2, [5, 5, 5])
    summary = trial.score([root])
    assert summary["skipped"] == 1 and not summary["included"]
    assert not sum(sum(counts.values()) for counts in summary["higher"].values())


@pytest.mark.parametrize("path", ["round-1/debrief.json", "round-2/debrief.json", "rating-1.json"])
def test_no_review_of_a_changed_private_file(coordinator, path):
    start, _, _ = coordinator
    root = start()
    round_trip(root, 1, [4, 4, 3])
    round_trip(root, 2, [5, 3, 3])
    with (root / path).open("a") as stream:
        stream.write(" ")
    with pytest.raises(ValueError):
        trial.score([root])


@pytest.mark.parametrize("other", [dict(seed=42), dict(role="vampire")])
def test_different_conditions_are_not_one_comparison(coordinator, other):
    start, _, _ = coordinator
    root = start()
    for n in [1, 2]:
        round_trip(root, n, [3, 4, 1])
    with pytest.raises(ValueError):
        trial.score([root, start(1, "different", **other)])


@pytest.mark.parametrize("change", [dict(scripted=True), dict(agents=[{}, {}]), dict(schema="other")])
def test_private_rehearsals_cannot_supply_an_impression(coordinator, change):
    start, _, _ = coordinator
    root = start()
    (root / "round-1").mkdir()
    trial.files.save(root / "round-1/debrief.json", dict(debrief(), **change))
    with pytest.raises(ValueError):
        trial.receipt(root, 1, trial.plan(root))


def test_plan_can_be_prepared_without_playing_and_never_replaces_a_previous_run(tmp_path, coordinator):
    _, calls, _ = coordinator
    root = tmp_path / "only-plan"
    command = ["prepare", str(root), "--seed", "9750", "--slot", "3"]
    trial.main(command)
    assert not calls and [f.name for f in root.iterdir()] == ["plan.json"]
    assert trial.plan(root)["watch_seed"] == 2632
    with pytest.raises(SystemExit):
        trial.main(command)
    assert not calls


def test_a_closed_window_does_not_get_a_rating_or_a_retry(coordinator, monkeypatch):
    start, _, _ = coordinator
    root = start()
    attempts = []

    async def closed(args):
        attempts.append(args.output)
        return None

    monkeypatch.setattr(trial.play_vigil, "run", closed)
    with pytest.raises(ValueError):
        asyncio.run(trial.play(root, 1))
    assert attempts == [root / "round-1"] and not (root / "receipt-1.json").exists()
    with pytest.raises(OSError):
        trial.rating(root, 1, trial.plan(root), [])


def test_a_changed_first_answer_during_the_second_play_is_detected(coordinator, monkeypatch):
    start, _, _ = coordinator
    root = start()
    round_trip(root, 1, [2, 3, 4])
    run = trial.play_vigil.run

    async def changed(args):
        with (root / "rating-1.json").open("a") as stream:
            stream.write(" ")
        return await run(args)

    monkeypatch.setattr(trial.play_vigil, "run", changed)
    with pytest.raises(ValueError, match="rating changed"):
        asyncio.run(trial.play(root, 2))
    assert not (root / "receipt-2.json").exists()
