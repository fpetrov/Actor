"""Regrade minimal local controls. No Unity, listeners, tokens or network."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_matrix as vm


def plan(**changes):
    raw = dict(study="vigil.panel.v1", seats=2, seconds=60, seeds=[1, 2], order_seed=54,
               arms={"open": {"channels": "both"}, "private": {"channels": "personal"}}, reference="open")
    return vm.Panel.model_validate({**raw, **changes})


@pytest.mark.parametrize("changes", [
    dict(seeds=[1, 1]), dict(seeds=[-1, 2]), dict(seats=9), dict(seconds=1000),
    dict(reference="none"), dict(arms={"open": {"channels": "meeting"}, "../..": {"channels": "both"}}),
    dict(callback="echo"), dict(study="another"),
])
def test_panel_is_bounded_and_contains_no_shell_or_path_overrides(changes):
    with pytest.raises(ValueError):
        plan(**changes)


def samples():
    for ref in (1, 2):
        role = "villager" if ref == 1 else "vampire"
        yield dict(ref=ref, actions=[], events=[], speech=[], evicted=0, allies=[],
                   estimates={str(3-ref): 1.}, profile={"projection_count": 2, "projection_ns": 8},
                   assignment="", suspect=2, summary=dict(role=role, result="village", survived=True,
                   operations=2, confirmed=1, interrupted=0, active_s=1., seconds=5., effects={}))


def make_panel(tmp_path, mismatch=False):
    p = plan()
    build = {"assembly": "b", "executable": "a"}
    vm.files.save(tmp_path / "panel.json", dict(panel=p.model_dump(), build=build, source=vm.source()))
    for seed, name in p.order():
        cfg = p.settings(seed, name, build)
        run = vm.files.Run(tmp_path / f"{seed}-{name}", cfg)
        players = list(samples())
        row = dict(seed=seed, fingerprint=name if mismatch else str(seed), winner="village",
                   **vm.conversations.grade(players))
        vm.files.save(run.path / f"match-{seed}.json", row)
        vm.files.save(run.path / f"private-{seed}.json", players)
        run.finish(dict(study=cfg["study"], config_sha256=run.config, **vm.conversations.summary([row])),
                   [vm.conversations])


def test_replay_resume_aggregate_and_hash_guard(tmp_path):
    p = plan()
    assert list(p.order()) == list(p.order()) and len(set(p.order())) == 4
    make_panel(tmp_path)
    out = tmp_path / "aggregate"
    vm.score(p, tmp_path, out)
    meta = vm.files.verify(out)
    assert set(meta["files_sha256"]) == {"cells.json", "config.json", "report.json"}
    report = vm.files.read_json(out / "report.json")
    assert report["paired"]["private"]["village_win"]["delta"] == 0
    assert report["totals"]["private"]["rates"]["recipient_reach"] is None
    (tmp_path / "1-open/private-1.json").write_text("[]")
    with pytest.raises(ValueError, match="artifact"):
        vm.score(p, tmp_path, tmp_path / "new")


def test_matching_seeds_with_different_roles_are_not_a_pair(tmp_path):
    make_panel(tmp_path, mismatch=True)
    with pytest.raises(ValueError, match="initial conditions"):
        vm.score(plan(), tmp_path, tmp_path / "bad")
