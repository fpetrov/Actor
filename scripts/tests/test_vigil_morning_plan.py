from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_morning as lab

PLAN = Path(__file__).parents[2] / "experiments/vigil-morning/plan.json"


def design():
    return lab.Plan.model_validate(lab.files.read_json(PLAN))


def fixture(split="train"):
    plan = design()
    config = dict(study=lab.SPEC, actions=list(lab.ACTIONS), ticks=lab.LIMIT, split=split,
                  plan=plan.model_dump(), runner=lab.files.checksum(lab.__file__))
    blocks = {}
    for seed, index in plan.cases(split):
        rows = []
        for slot, action in enumerate(plan.assignments(seed, index)):
            trade = lab.trade(seed, slot)
            scores = dict(order=150, provision=140, search=136 if trade % 2 == 0 else 118)
            t = scores[action]
            rows.append(dict(trade=trade, role="werewolf" if slot == 3 else "villager",
                             time="0" * t + "3" * (451 - t), chosen=action if slot < 2 else None))
        case = f"{seed}-{index}"
        blocks[case] = dict(manifest=lab.files.digest(case), logs=lab.files.digest("logs"),
                            start=lab.files.digest(seed), seats=rows)
    return config, blocks


def test_independent_permutations_balanced_with_disjoint_evaluation_starts():
    plan = design()
    assert len(list(plan.cases("train"))) == 144
    for s in plan.train:
        for i in range(4):
            assert sorted(plan.assigned(s, i)) == sorted(lab.ACTIONS)
    assert len({tuple(plan.assigned(s, 1)) for s in plan.train}) == 6
    assert any(plan.assigned(s, 1) != plan.assigned(s, 3) for s in plan.train)
    with pytest.raises(ValueError):
        list(plan.cases("test"))
    with pytest.raises(ValueError):
        lab.Plan.model_validate(dict(plan.model_dump(), pilot=plan.train[:2]))


def test_exact_policy_from_time_masks_and_replay(tmp_path):
    config, blocks = fixture()
    result = lab.fit(config, blocks)
    assert result["choices"] == ["order", "search"] * 3
    assert result["pooled"]["choice"] == "search"
    assert result["totals"] == dict(matched=96, never=48, eligible=288)
    assert result["by_trade"]["trade.1"]["blocks"] == 16
    folder = tmp_path / "study"
    archive = lab.files.Run(folder, config)
    lab.files.save(folder / "blocks.json", blocks)
    archive.finish(result, lab.modules())
    assert lab.verify(folder) == result
    with (folder / "blocks.json").open("a") as f:
        f.write(" ")
    with pytest.raises(ValueError):
        lab.verify(folder)


def test_incomplete_eligibility_cannot_replace_a_paired_unit_and_pilots_cannot_train():
    config, blocks = fixture("pilot")
    blocks["1640-0"]["seats"][0]["chosen"] = None
    result = lab.fit(config, blocks)
    assert result["totals"] == dict(matched=3, never=2, partial=1, eligible=11)
    assert not {"choices", "pooled", "by_trade"}.intersection(result)


@pytest.mark.parametrize("kind", ["omit", "repeat", "role", "order", "trace", "start", "logs", "trade", "leak"])
def test_reject_malformed_records_and_swapped_interventions(kind):
    config, blocks = fixture("pilot")
    row = blocks["1640-1"]
    first = row["seats"][0]
    if kind == "omit":
        blocks.pop("1640-2")
    elif kind == "repeat":
        row["manifest"] = blocks["1640-2"]["manifest"]
    elif kind == "role":
        row["seats"][3]["role"] = "vampire"
    elif kind == "order":
        first["chosen"] = blocks["1640-2"]["seats"][0]["chosen"]
    elif kind == "trace":
        first["time"] = "-" * 451
    elif kind == "start":
        row["start"] = lab.files.digest(55)
    elif kind == "logs":
        row["logs"] = 5
    elif kind == "trade":
        first["trade"] = -1
    elif kind == "leak":
        first["speaker"] = "private"
    with pytest.raises(ValueError):
        lab.fit(config, blocks)


def test_compact_rows_are_lossless():
    original = dict(trade=5, role="villager", chosen="search", samples=[[0, 0], [14, 2], [450, 1]])
    assert lab.unpack(lab.compress(deepcopy(original))) == original


def transfer_archive(tmp_path, split="train", uniform=False):
    config, blocks = fixture(split)
    config["build"] = {"assembly": "test", "executable": "test"}
    if uniform:
        for block in blocks.values():
            for row in block["seats"]:
                row["time"] = "0" * 451
    folder = tmp_path / split
    run = lab.files.Run(folder, config)
    lab.files.save(folder / "blocks.json", blocks)
    run.finish(lab.fit(config, blocks), lab.modules())
    return folder, config["build"]


def test_complete_test_panel_cannot_swap_arms_reuse_starts_or_change_player(tmp_path):
    folder, build = transfer_archive(tmp_path)
    matrix = lab.vigil_matrix
    panel = matrix.Panel.model_validate(lab.transfer(folder, build))
    matrix.check_opening(panel, build, folder)
    assert set(panel.arms) == {"order", "provision", "search", "repeat", "adaptive"}
    assert panel.arms["order"] == panel.arms["repeat"]
    assert panel.arms["adaptive"].first_jobs == ["order", "search"] * 3
    assert panel.seeds == design().test
    assert panel.settings(1730, "search", build)["first_jobs"] == ["search"] * 6
    with pytest.raises(ValueError):
        matrix.check_opening(panel, build, None)
    with pytest.raises(ValueError):
        matrix.check_opening(panel, {}, folder)
    panel.seeds[0] = design().train[0]
    with pytest.raises(ValueError):
        matrix.check_opening(panel, build, folder)
    raw = panel.model_dump()
    raw["arms"]["order"].pop("first_jobs")
    with pytest.raises(ValueError):
        matrix.Panel.model_validate(raw)


def test_fixed_selection_reuses_test_arm_and_pilot_is_excluded(tmp_path):
    folder, build = transfer_archive(tmp_path, uniform=True)
    assert set(lab.transfer(folder, build)["arms"]) == {"order", "repeat", "provision", "search"}
    pilot, _ = transfer_archive(tmp_path, "pilot")
    with pytest.raises(ValueError):
        lab.transfer(pilot, build)


def test_compile_installed_policy_keeps_only_actions_and_training_checksum(tmp_path):
    import vigil_strategy

    pilot, _ = transfer_archive(tmp_path, "pilot")
    with pytest.raises(ValueError):
        vigil_strategy.compile_profile("rules", opening=pilot)
    folder, _ = transfer_archive(tmp_path)
    profile = vigil_strategy.compile_profile("rules", opening=folder)
    assert profile.open().first_job.policy.choices == ("order", "search") * 3
    assert len(profile.encode()) < 512 and b"samples" not in profile.encode()

def test_a_disjoint_shard_cannot_start_with_a_different_build(tmp_path, monkeypatch):
    import asyncio

    study = design()
    build = dict(assembly="1"*64)
    monkeypatch.setattr(lab.vigil_study, "identify", lambda _: build.copy())
    monkeypatch.setattr(lab, "play_case", lambda *_: pytest.fail("Opened a room before checking the plan"))
    player = tmp_path / "player"
    config = lab.configuration(study, player, "train")
    lab.files.pin_plan(tmp_path / "plan.json", config)
    build.update(assembly="2"*64)
    with pytest.raises(ValueError, match="plan"):
        asyncio.run(lab.run(tmp_path, study, player, "train", 1, 2, 1))
    with pytest.raises(ValueError, match="plan"):
        lab.score(tmp_path, study, player, "train", tmp_path / "rejected")
    assert list(tmp_path.iterdir()) == [tmp_path / "plan.json"]
    lab.files.check_plan(tmp_path / "plan.json", config)


def test_full_watches_and_installed_first_job_derive_from_identical_training_rows():
    from pathlib import Path
    import json
    import vigil_morning
    import vigil_strategy

    root = Path(__file__).parents[2]
    fit = root / "docs/research/results/vigil-morning-fit"
    config = json.loads((fit / "config.json").read_text())
    expected = vigil_morning.transfer(fit, config["build"])
    assert expected == json.loads((root / "experiments/vigil-social/morning.json").read_text())
    assert set(expected["arms"]) == {"order", "repeat", "provision", "search"}
    assert len(expected["seeds"]) == 18 and not set(expected["seeds"]) & set(config["plan"]["train"])
    profile = vigil_strategy.compile_profile("rules", opening=fit)
    installed = (root / "examples/vigil/morning.json").read_bytes()
    assert profile.encode() == installed
    assert json.loads(installed)["settings"]["first_jobs"] == ["provision"] * 6
