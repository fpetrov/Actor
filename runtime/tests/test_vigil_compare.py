import importlib
from pathlib import Path

import pytest

from actor_autonomy.learning import Demonstration, Experience
from actor_vigil import training


@pytest.fixture
def compare(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("vigil_compare")


def game():
    people, traces = [], []
    for role in ("villager", "villager", "werewolf"):
        village = role == "villager"
        key = training.SPEC + ":" + training.TEAMS[role] + ":night"
        choices = ("assist", "lamp")
        example = Experience(key, choices, "lamp", 5, .2, status="terminated", outcome=1. if village else -1.)
        traces.append(training.records([example], [Demonstration(key, choices, "lamp", "local")]))
        people.append({"role": role, "survived": village, "result": "village", "won": village,
            "exit": "terminated", "seconds": 90., "waiting_s": 60., "active_s": 30., "overhead_s": 0.,
            "effects": {"rescue": 1} if village else {}, "waits": {"recovery": 20.}, "stops": {},
            "selected": {"local": 1}, "confirmed_per_min": .67,
            "confirmed": 1, "operations": 1, "jobs": 1, "interrupted": 0})
    return {"participants": people, "winner": "village", "completed": True}, traces


def test_measure_by_room_and_ignore_time_disabled(compare):
    data = compare.measures(*game())
    assert data["villager_survival"] == 1 and data["marked_survival"] == 0 and data["recovered"] == 2
    assert data["opportunities"] == data["guided"] == data["overrides"] == 3
    assert data["waiting_available_villager"] == 40


@pytest.mark.parametrize("issue", ("incomplete", "adversary", "winner", "labels", "exit"))
def test_inconsistent_endings_fail_closed(compare, issue):
    match, tape = game()
    if issue == "incomplete":
        match["completed"] = False
    elif issue == "adversary":
        match["participants"][1]["role"] = "werewolf"
    elif issue == "winner":
        tape[0]["transitions"][-1]["outcome"] = -1
    elif issue == "labels":
        tape[0]["decisions"][0]["action"] = "assist"
    else:
        match["participants"][1]["exit"] = "timeout"
    with pytest.raises(ValueError):
        compare.measures(match, tape)


def test_pairing_requires_same_seeds_fingerprints_settings_and_fitted_weights(compare, tmp_path):
    saved = {}
    def make(policy, seed=3, fingerprint="one", model=None, seats=3):
        c = {"study": "vigil.director.v1", "policy": policy, "seats": seats, "seconds": 120,
             "convene": False, "seeds": [seed], "player_sha256": "same", "model_sha256": model}
        run = compare.artifacts.Run(tmp_path / (policy + str(len(saved))), c)
        m, traces = game()
        m.update(seed=seed, fingerprint=fingerprint)
        compare.artifacts.save(run.path / f"private-{seed}.json", traces)
        compare.artifacts.save(run.path / f"match-{seed}.json", m)
        if policy == "train":
            compare.artifacts.save(run.path / "policy.json", {
                "study": "vigil.training.v1", "seeds": [seed],
                "policy": training.Tactics().fit([training.restore(t) for t in traces]).export()})
        run.finish(compare.vigil_study.summarize([m]), [training])
        saved[run.path] = c
        return run.path
    train, baseline = make("train", 1), make("rules")
    model = compare.artifacts.checksum(train / "policy.json")
    arm = make("q", model=model)
    output = compare.execute(train, baseline, [arm], tmp_path / "report")
    assert output["arms"]["q"]["vs_rules"]["village_won"]["ci95"] is None
    for n, wrong in enumerate([{"seed": 5}, {"fingerprint": "new"}, {"model": "unfitted"}, {"seats": 4}]):
        with pytest.raises(ValueError):
            compare.execute(train, baseline, [make("q", **{"model": model, **wrong})], tmp_path / f"bad-{n}")


@pytest.mark.parametrize("system", ["macos", "win"])
def test_player_identity_includes_managed_game_code(compare, system, tmp_path):
    if system == "macos":
        player = tmp_path / "Vigil.app/Contents/MacOS/Vigil"
        assembly = tmp_path / "Vigil.app/Contents/Resources/Data/Managed/Assembly-CSharp.dll"
    else:
        player = tmp_path / "Vigil.exe"
        assembly = tmp_path / "Vigil_Data/Managed/Assembly-CSharp.dll"
    player.parent.mkdir(parents=True, exist_ok=True)
    assembly.parent.mkdir(parents=True, exist_ok=True)
    player.write_bytes(b"Unity")
    assembly.write_bytes(b"before")
    before = compare.vigil_study.identify(player)
    assembly.write_bytes(b"after")
    after = compare.vigil_study.identify(player)
    assert before["executable"] == after["executable"] and before["assembly"] != after["assembly"]


def test_route_renewal_is_the_only_permitted_change(compare, tmp_path):
    def arm(name, *, setup="same", source=training, **extra):
        config = {"study": "vigil.director.v1", "policy": "rules", "seats": 3,
                  "seconds": 140, "convene": True, "seeds": [7], "player_sha256": "player",
                  "assembly_sha256": "assembly", "keeper": True, "model_sha256": None, **extra}
        run = compare.artifacts.Run(tmp_path / name, config)
        match, traces = game()
        match.update(seed=7, fingerprint=setup)
        compare.artifacts.save(run.path / "match-7.json", match)
        compare.artifacts.save(run.path / "private-7.json", traces)
        run.finish(compare.vigil_study.summarize([match]), [source])
        return run.path

    fixed = arm("fixed")
    treatment = arm("renew", renew_routes=True)
    output = tmp_path / "report"
    scores = compare.routes(fixed, [treatment], output)
    assert scores["arms"]["renew"]["vs_fixed"]["rescues"] == {"delta": 0., "blocks": 1, "ci95": None}
    assert compare.artifacts.verify(output)["source_sha256"]
    assert "private" not in compare.artifacts.canonical(compare.artifacts.read_json(output / "blocks.json"))
    for i, change in enumerate([dict(setup="altered"), dict(assembly_sha256="stale"), dict(keeper=False),
                                dict(convene=False), dict(source=compare), dict(renew_routes=False)]):
        alternative = arm(f"bad-{i}", **{"renew_routes": True, **change})
        with pytest.raises(ValueError):
            compare.routes(fixed, [alternative], tmp_path / "reject")
    with pytest.raises(ValueError):
        compare.routes(treatment, [fixed], tmp_path / "reject")
    assert not (tmp_path / "reject").exists()


def test_refit_catches_a_valid_but_unrelated_training_table(compare, tmp_path):
    run = compare.artifacts.Run(tmp_path / "train", {
        "policy": "train", "seeds": [1], "study": "vigil.director.v1", "seats": 3})
    match, traces = game()
    match.update(seed=1, fingerprint="x")
    compare.artifacts.save(run.path / "private-1.json", traces)
    compare.artifacts.save(run.path / "match-1.json", match)
    compare.artifacts.save(run.path / "policy.json", {
        "study": "vigil.training.v1", "seeds": [1], "policy": training.Tactics().export()})
    run.finish(compare.vigil_study.summarize([match]), [training])
    with pytest.raises(ValueError, match="training decisions"):
        compare.check(run.path)
