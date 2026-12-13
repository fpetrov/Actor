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


def test_verified_tables_are_bound_to_matching_arms():
    source = Path(__file__).resolve().parents[2] / "docs/research/results/counsel-v1"
    b = vm.vigil_guides.Bundle("ensemble", decisions=source)
    p = plan(arms={"open": {"channels": "personal", "guide": "ensemble"},
                   "random": {"channels": "personal", "guide": "random"}})
    cfg = p.settings(1, "open", {"assembly": "x"}, {"open": b.identity})
    assert cfg["strategy"]["guide"] == "ensemble" and "guide" not in cfg
    with pytest.raises(ValueError, match="unexpected"):
        p.settings(1, "random", {}, {"random": b.identity})
    first, counts = b.seat(0, 0)
    second, separate = b.seat(0, 1)
    assert first.select("vote_wrong", ("speaker", "abstain"), "abstain", 1) == "speaker"
    assert counts["ensemble"] == 1 and not second.decisions and not separate


def test_native_exploration_to_fitted_policy_rejects_evaluation_leakage(tmp_path):
    root = tmp_path / "train"
    p = plan()
    build = {"executable": "compiled", "assembly": "immutable"}
    cfg = p.settings(1, "private", build) | {"strategy": {"guide": "explore"}, "seeds": [20, 21, 22, 23]}
    run = vm.files.Run(root, cfg)
    matches = []
    for seed in cfg["seeds"]:
        people = list(samples())
        choice = "ask" if seed % 2 else "silence"
        result = "village" if seed % 2 else "monster"
        for seat in people:
            seat.update(sources={}, advice=[])
            seat["summary"]["result"] = result
        people[0].update(sources={"random": 1},
            advice=[dict(key="ask", default="ask", action=choice, labels=["ask", "silence"], revision=3)],
            speech=[dict(status="succeeded" if choice == "ask" else "withheld", choice=choice, revision=3,
                         topic="inquire", reply=0, voice="council")])
        row = dict(seed=seed, fingerprint=str(seed), winner=result, **vm.conversations.grade(people))
        vm.files.save(run.path / f"match-{seed}.json", row)
        vm.files.save(run.path / f"private-{seed}.json", people)
        matches.append(row)
    run.finish(dict(study=cfg["study"], config_sha256=run.config, **vm.conversations.summary(matches)),
               [vm.conversations])
    out = tmp_path / "fitted"
    vm.vigil_guides.fit(root, out)
    with pytest.raises(ValueError, match="split"):
        vm.vigil_guides.Bundle("q", fitted=out, test=[27, 21], build=build)
    with pytest.raises(ValueError, match="build"):
        vm.vigil_guides.Bundle("q", fitted=out, test=[40], build={"executable": "other"})
    b = vm.vigil_guides.Bundle("q", fitted=out, test=[26, 27], build=build)
    agent, sources = b.seat(1, 1)
    assert agent.select("ask", ("ask", "silence"), "silence", 3) == "ask"
    assert sources["q"] == 1


def test_conduct_binds_to_the_match_but_does_not_change_old_treatment_keys():
    p = plan(arms={"open": {"channels": "personal", "conduct": "standard"},
                   "joint": {"channels": "personal", "conduct": "combined"}})
    assert "conduct" not in p.model_dump()["arms"]["open"]
    assert "conduct" not in p.settings(1, "open", {})
    assert p.settings(2, "joint", {})["conduct"] == "combined"
    with pytest.raises(ValueError):
        plan(arms={"open": {"channels": "personal", "conduct": "telepathic"},
                   "joint": {"channels": "personal"}})


def test_factorial_contrasts_hold_other_rules_constant_and_preserve_blocks():
    protocol = Path(__file__).resolve().parents[2] / "experiments/vigil-social/coordination.json"
    p = vm.Panel.model_validate(vm.files.read_json(protocol))
    assert len(list(p.order())) == 80
    values = {"standard": 0., "repeat": 10., "audience": 1., "partners": 3., "combined": 6.}
    reports = {name: ({}, {s: {"outcome": level + s} for s in p.seeds}) for name, level in values.items()}
    effects = vm.conduct_effects(p, reports)["conduct"]["contrasts"]["outcome"]
    assert effects["first"]["delta"] == 2.
    assert effects["second"]["delta"] == 4.
    assert effects["interaction"] == {"delta": 2., "ci95": [2., 2.], "blocks": 16}
    raw = p.model_dump()
    raw["arms"]["partners"]["channels"] = "local"
    assert not vm.conduct_effects(vm.Panel.model_validate(raw), reports)
    reports["combined"][1].pop(p.seeds[-1])
    with pytest.raises(ValueError, match="blocks"):
        vm.conduct_effects(p, reports)


def test_role_specific_route_renewal_preserves_other_watches_and_factorial_order():
    protocol = Path(__file__).resolve().parents[2] / "experiments/vigil-social/routes.json"
    p = vm.Panel.model_validate(vm.files.read_json(protocol))
    assert len(list(p.order())) == 60
    assert not p.settings(980, "fixed", {})["renew"]
    assert "routes" not in p.settings(981, "both", {}) and "routes" not in p.model_dump()["arms"]["both"]
    assert p.settings(981, "monster", {})["routes"] == "monster"
    assert p.settings(981, "village", {})["routes"] == "village"
    scores = {"fixed": 3., "repeat": 0., "village": 5., "monster": 2., "both": 6.}
    reports = {name: ({}, {s: {"saved": level} for s in p.seeds}) for name, level in scores.items()}
    results = vm.route_effects(p, reports)["routes"]
    assert results["arms"] == ("fixed", "village", "monster", "both")
    assert results["contrasts"]["saved"]["interaction"]["delta"] == 2.
    assert not vm.conduct_effects(p, reports)
    raw = p.model_dump()
    raw["arms"]["monster"]["silent"] = True
    assert not vm.route_effects(vm.Panel.model_validate(raw), reports)


def test_legacy_locked_flag_and_mutually_exclusive_routes():
    from argparse import Namespace
    assert vm.vigil_social.route_mode(Namespace(locked=True)) == "neither"
    assert vm.vigil_social.route_mode(Namespace(locked=False)) == "both"
    assert vm.vigil_social.route_mode(Namespace(locked=False, routes="village")) == "village"
    with pytest.raises(ValueError):
        vm.vigil_social.route_mode(Namespace(locked=True, routes="monster"))


def test_predeclared_budget_contrast_requires_matching_arms():
    source = Path(__file__).parents[2] / "experiments/vigil-social/inquiry.json"
    panel = vm.Panel.model_validate_json(source.read_text())
    assert len(list(panel.order())) == 60
    reports = {name: ({}, {seed: {"mirror_before_vote": value} for seed in panel.seeds})
               for name, value in (("frugal", 1), ("express", 2))}
    result = vm.cost_effects(panel, reports)
    assert result["frugal_minus_express"]["mirror_before_vote"]["delta"] == -1
    panel.arms["express"] = panel.arms["express"].model_copy(update={"routes": "neither"})
    assert not vm.cost_effects(panel, reports)


def test_wording_trials_have_two_controls_and_three_incremental_contrasts():
    p = vm.Panel.model_validate_json((Path(__file__).parents[2] / "experiments/vigil-social/reword.json").read_text())
    assert len(list(p.order())) == 60 and "dialogue" not in plan().settings(1, "open", {})
    reports = {name: ({}, {k: {"pledges": i} for k in p.seeds}) for i, name in enumerate(vm.repair.MODES)}
    assert p.settings(1100, "literal", {})["dialogue"] == "literal"
    changes = vm.repair_effects(p, reports)["clarification"]
    assert changes["passing_minus_expanded"]["pledges"]["delta"] == 1
    assert changes["pause_minus_passing"]["pledges"]["delta"] == 1
    assert changes["pause_minus_original"]["pledges"]["delta"] == 4
    p.arms["pause"] = p.arms["pause"].model_copy(update={"conduct": "combined"})
    assert not vm.repair_effects(p, reports)
    with pytest.raises(ValueError):
        plan(arms={"open": {"channels": "personal"}, "few": {"channels": "personal", "dialogue": "literal"}})


def test_aid_controls_and_preregistered_comparisons():
    panel = vm.Panel.model_validate_json((Path(__file__).parents[2] / "experiments/vigil-social/care.json").read_text())
    assert len(list(panel.order())) == 72 and panel.arms["repeat"] == panel.arms["standard"]
    reports = {name: ({}, {k: {"successful_rescues": i} for k in panel.seeds})
               for i, name in enumerate(panel.arms)}
    contrasts = vm.aid_effects(panel, reports)["aid"]
    assert len(contrasts) == 4 and contrasts["pledges_minus_total"]["successful_rescues"]["delta"] == 1
    panel.arms["total"] = panel.arms["total"].model_copy(update={"channels": "local"})
    assert list(vm.aid_effects(panel, reports)["aid"]) == ["greedy_minus_signal"]


def test_timing_factorial_keeps_false_and_missed_votes_separate():
    file = Path(__file__).resolve().parents[2] / "experiments/vigil-social/timing.json"
    p = vm.Panel.model_validate_json(file.read_bytes())
    assert len(p.seeds) == 12 and p.settings(1260, "rush", {})["conduct"] == "early"
    assert "conduct" not in p.settings(1260, "recent", {})
    # Paired recency effect +.25 with the regular opposition, -.50 with early cover.
    reports = {a: ({}, {seed: {"correct": x} for seed in p.seeds}) for a, x in
               (("early", .5), ("recent", .75), ("rush", 0), ("evidence", .5))}
    result = vm.timing_effects(p, reports)["timing"]
    assert result["arms"] == ["evidence", "recent", "early", "rush"]
    contrasts = result["contrasts"]["correct"]
    assert contrasts["late"]["delta"] == .25 and contrasts["early"]["delta"] == -.5
    assert contrasts["within_evidence"]["delta"] == 0 and contrasts["within_recent"]["delta"] == -.75
    assert contrasts["interaction"]["delta"] == -.75
    assert contrasts["first"]["delta"] == -.125
    assert not vm.route_effects(p, reports)
    p.arms["early"] = p.arms["early"].model_copy(update={"routes": "village"})
    assert not vm.timing_effects(p, reports)
    people = list(samples())
    people.append(dict(people[0], ref=3, estimates={"1": .5, "2": .5}))
    people[0]["estimates"] = {"2": .5, "3": .5}
    for vote, mistake, abstention in [(0, 0, .5), (3, .5, 0), (2, 0, 0)]:
        people[0]["actions"] = [dict(goal="vote", ok=True, target=vote)]
        _, rows = vm.cohort({1: vm.conversations.grade(people)})
        assert rows[1]["mistaken_ballots_per_civilian"] == mistake
        assert rows[1]["abstentions_per_civilian"] == abstention
    people[0]["actions"] = [dict(goal="vote", ok=False, target=2)]
    _, rows = vm.cohort({1: vm.conversations.grade(people)})
    assert rows[1]["mistaken_ballots_per_civilian"] == rows[1]["abstentions_per_civilian"] == 0

@pytest.mark.parametrize("mode", ["live_prefix", "live_prefix_cycle"])
def test_header_reuse_is_a_per_watch_cpu_only_treatment(mode, monkeypatch):
    from types import SimpleNamespace
    guides = vm.vigil_guides
    monkeypatch.setattr(guides, "version", lambda key: "test")
    with pytest.raises(ValueError, match="only on CPU"):
        guides.model(["live", mode], Path("not-loaded"), "mps")
    with pytest.raises(ValueError, match="only on CPU"):
        guides.Bundle(mode, engine=SimpleNamespace(device="mps"))
    base = SimpleNamespace(device="cpu")
    group = guides.Bundle(mode, engine=base)
    first, second = group.worker(4), group.worker(4)
    assert group.identity["guide"] == mode and group.identity["device"] == "cpu"
    assert first._engine is not second._engine
    assert first._engine.engine is second._engine.engine is base
    assert first.cycle == mode.endswith("_cycle")
    assert guides.Bundle("live", engine=base).worker(2)._engine is base


def test_morning_measurements_round_trip_and_cannot_change_the_trade_treatment():
    players = list(samples())
    choices = ["order"] * 6
    for slot, p in enumerate(players):
        p["first_jobs"] = choices
        p["morning"] = dict(trade=slot, role=p["summary"]["role"], chosen=None,
                            samples=[[t, int(t >= 100) + 2 * int(t >= 300)] for t in range(0, 451, 5)])
    vm.morning.check_assignment(players, 6, choices)
    scores = vm.conversations.grade(players)
    _, metrics = vm.cohort({6: scores})
    assert metrics[6]["morning_work_s"] == 15
    assert metrics[6]["morning_ready_s"] == 15
    assert metrics[6]["morning_kit_s"] == 35
    assert metrics[6]["opening_choices"] == 0
    with pytest.raises(ValueError):
        vm.morning.check_assignment(players, 7, choices)
    with pytest.raises(ValueError):
        vm.morning.check_assignment(players, 6, None)
    del players[1]["morning"]
    with pytest.raises(ValueError):
        vm.conversations.grade(players)


def test_judgments_need_the_same_observation_scope_and_an_active_council():
    path = Path(__file__).resolve().parents[2] / "experiments/vigil-social/verdict.json"
    p = vm.Panel.model_validate_json(path.read_bytes())
    assert len(list(p.order())) == 80
    assert p.settings(1800, "plain_village", {})["endorsement"] == "village"
    assert "endorsement" not in plan().settings(1, "open", {})
    data = p.model_dump()
    data["arms"]["repeat"]["channels"] = "local"
    with pytest.raises(ValueError):
        vm.Panel.model_validate(data)
    data["arms"]["repeat"] = dict(channels="personal")
    with pytest.raises(ValueError):
        vm.Panel.model_validate(data)
    values = dict(formal=3, repeat=0, plain_village=1, plain_monster=5, plain_both=2)
    results = {a: ({}, {i: dict(resident_correct=x) for i in p.seeds}) for a, x in values.items()}
    e = vm.endorsement_effects(p, results)["endorsement"]
    assert e["arms"] == ("formal", "plain_village", "plain_monster", "plain_both")
    assert {k: d["delta"] for k, d in e["contrasts"]["resident_correct"].items()} == dict(
        first=-2.5, second=1.5, interaction=-1.)


def test_first_council_tally_is_not_folded_into_last_confirmed_ballot_metrics():
    players = list(samples())
    for p in players:
        seat = p["ref"]
        p["verdict"] = dict(informal=False, day=1, ending="expelled", works=1, ballot=dict(
            seats=[1, 2, 3, 4], votes=[1, 3, 0, 0], expelled=2, tied=False, self_ref=seat, own=3-seat))
    score = vm.conversations.grade(players)
    _, numbers = vm.cohort({8: score})
    assert numbers[8]["resident_correct"] == 2 and numbers[8]["correct_exile"] == 1
    assert numbers[8]["unverified_choices"] == 2
    assert numbers[8]["correct_ballots_per_civilian"] == 0
    players[0].pop("verdict")
    with pytest.raises(ValueError, match="Partial verdict"):
        vm.conversations.grade(players)


def test_only_compare_sharing_and_privacy_with_full_measurement_and_common_strategy():
    path = Path(__file__).parents[2] / "experiments/vigil-social/sharing.json"
    panel = vm.Panel.model_validate(vm.files.read_json(path))
    reports = {k: (None, {s: {"help": n} for s in panel.seeds})
               for k, n in zip(panel.arms, [2, 3, 1, 5], strict=True)}
    x = vm.sharing_effects(panel, reports)["exchange"]["contrasts"]["help"]
    assert x["open"]["delta"] == 1 and x["personal"]["delta"] == 4
    assert x["sharing"]["delta"] == 2 and x["interaction"]["delta"] == 3
    changed = panel.model_dump()
    changed["arms"]["personal"]["memory"] = "direct"
    assert not vm.sharing_effects(vm.Panel.model_validate(changed), reports)
    changed["arms"]["personal"]["stock"] = False
    with pytest.raises(ValueError, match="equally"):
        vm.Panel.model_validate(changed)

def test_response_requires_a_common_measurement_and_paired_controls():
    plan = Path(__file__).parents[2] / "experiments/vigil-social/response.json"
    panel = vm.Panel.model_validate_json(plan.read_text())
    assert len(list(panel.order())) == 48 and panel.arms["repeat"] == panel.arms["standard"]
    reports = {name: ({}, {seed: {"aid_unconfirmed_s": i} for seed in panel.seeds})
               for i, name in enumerate(panel.arms)}
    for name in reports:
        assert panel.settings(2000, name, {})["aid_window"]
    contrast = vm.aid_effects(panel, reports)["aid"]
    assert contrast["attentive_minus_monitor"]["aid_unconfirmed_s"]["delta"] == 1
    invalid = panel.model_dump()
    del invalid["arms"]["repeat"]["aid_window"]
    with pytest.raises(ValueError):
        vm.Panel.model_validate(invalid)


async def test_family_switch_before_join_and_fresh_gate_each_room(tmp_path, monkeypatch):
    from actor_autonomy.inference import Cue
    from actor_research import providers, qwen, smol
    from actor_vigil.counsel import SITUATIONS

    guides = vm.vigil_guides
    calls = []
    class Fake:
        def __init__(self, path, *, repository, device):
            self.repository = repository
            assert path == tmp_path / repository.split("/")[1] and device == "cpu"

        def answer(self, items, style, *, cycle=False):
            calls.append((self.repository, style, cycle, "My current state" in items[0].question))
            return providers.Reply("completed", .01, {"q00": "A"}, dict(input_tokens=32, cached_input_tokens=0,
                                   total_tokens=32, output_tokens=0), 0)

    monkeypatch.setattr(guides, "version", lambda _: "fixture")
    monkeypatch.setattr(providers, "LocalChoice", Fake)
    pool = guides.model(["live", "smol_brief", "smol"], tmp_path, "cpu")
    task = Cue("ask", SITUATIONS["ask"].actions, dict.fromkeys(
        ("field", "marked", "work", "aid", "partners", "sight", "suspicion", "conflict"), False))
    brief, detailed, other = (guides.Bundle(mode, engine=pool) for mode in ("smol_brief", "smol", "live"))
    with pytest.raises(ValueError):
        other.worker(4)
    for ensemble in (brief, detailed, other):
        ensemble.prepare()
        worker = ensemble.worker(4)
        assert worker.capacity == 4 and worker.calls == 24 and worker.seed == 3371
        try:
            assert await worker(task) in task.options
        finally:
            await worker.close()
        assert worker.profile["computed"] == 1
        del worker
    assert calls == [(smol.REPO, "evidence", False, False), (smol.REPO, "brief", False, True),
                     (smol.REPO, "evidence", False, True), (qwen.REPO, "evidence", False, False),
                     (qwen.REPO, "evidence", False, True)]
    with pytest.raises(ValueError):
        brief.worker(4)
    pool.release()
    assert pool.current is pool.repository is None


def test_bell_readiness_requires_equal_capture_and_a_matched_kit_control():
    source = Path(__file__).parents[2] / "experiments/vigil-social/standby.json"
    panel = vm.Panel.model_validate_json(source.read_text())
    assert len(list(panel.order())) == 48 and panel.arms["repeat"] == panel.arms[panel.reference]
    reports = {name: ({}, {seed: {"near_at_ring": i} for seed in panel.seeds})
               for i, name in enumerate(panel.arms)}
    for name in reports:
        assert panel.settings(2070, name, {})["bell_window"]
    pair = vm.conduct_pair(panel, reports, "standby", "equipped")
    assert pair["standby_minus_equipped"]["near_at_ring"]["delta"] == 1
    invalid = panel.model_dump()
    invalid["arms"]["standby"]["channels"] = "both"
    assert not vm.conduct_pair(vm.Panel.model_validate(invalid), reports, "standby", "equipped")
    del invalid["arms"]["repeat"]["bell_window"]
    with pytest.raises(ValueError, match="equally"):
        vm.Panel.model_validate(invalid)


def test_job_rotation_is_applied_to_every_treatment_in_the_same_panel():
    plain = plan()
    assert "trade_cycle" not in plain.settings(1, "open", {})
    trial = dict(channels="personal", trade_cycle=True, conduct="frugal")
    with pytest.raises(ValueError, match="Rotate professions"):
        plan(arms={"open": trial, "other": dict(trial, trade_cycle=False)})
    cycle = plan(arms={"open": trial, "other": dict(trial, conduct="express")})
    assert cycle.settings(1, "open", {})["trade_cycle"] is True


def test_each_profession_gets_two_lobby_assignments_at_each_position():
    config = Path(__file__).parents[2] / "experiments/vigil-social/professions.json"
    panel = vm.Panel.model_validate_json(config.read_text())
    assert len(list(panel.order())) == 36 and all(a.trade_cycle for a in panel.arms.values())
    for i in range(panel.seats):
        assert sorted(vm.morning.trade(s, i) for s in panel.seeds) == sorted(list(range(6)) * 2)

def test_scoring_rejects_boolean_and_numeric_configuration_substitution(tmp_path):
    p = plan()
    make_panel(tmp_path)
    path = tmp_path / "panel.json"
    doc = vm.files.read_json(path)
    doc["panel"]["seeds"][0] = True
    assert doc["panel"] == p.model_dump()
    path.write_text(vm.files.canonical(doc))
    with pytest.raises(ValueError, match="recorded"):
        vm.score(p, tmp_path, tmp_path / "rejected")
    assert not (tmp_path / "rejected").exists()


def test_resume_rechecks_types_against_the_manifest_before_looking_at_trajectories(tmp_path):
    config = plan().settings(1, "open", {"build": "first"})
    folder = tmp_path / "first"
    vm.files.Run(folder, dict(config, seeds=[True])).finish({}, [])
    with pytest.raises(ValueError, match="Unexpected treatment"):
        vm.trajectories(folder, config)


def test_one_minute_clock_is_measured_for_the_entire_panel_including_silent_watches():
    path = Path(__file__).parents[2] / "experiments/vigil-social/verdict-minute.json"
    p = vm.Panel.model_validate_json(path.read_bytes())
    assert len(list(p.order())) == 80
    assert all(p.settings(2700, k, {})["discussion_seconds"] == 60 for k in p.arms)
    assert "discussion_seconds" not in plan().settings(1, "open", {})
    for duration in (23, None, 60., "60", True):
        raw = p.model_dump()
        raw["arms"]["repeat"]["discussion_seconds"] = duration
        with pytest.raises(ValueError):
            vm.Panel.model_validate(raw)
    raw = p.model_dump()
    for arm in raw["arms"].values():
        del arm["endorsement"]
    with pytest.raises(ValueError, match="verdicts"):
        vm.Panel.model_validate(raw)
    players = list(samples())
    for guest in players:
        guest.update(council_clock=None, verdict=dict(informal=False, day=1, ending="ready", works=2, ballot=None))
    score = vm.conversations.grade(players)
    _, numbers = vm.cohort({8: score})
    assert score["counts"]["clock_games"] == 1
    assert all(numbers[8][m] == 0 for m in vm.council_time.METRICS)
    players[1].pop("council_clock")
    with pytest.raises(ValueError, match="clock"):
        vm.conversations.grade(players)


def test_visits_preserve_assignment_control_and_rotate_trades():
    path = Path(__file__).parents[2] / "experiments/vigil-social/visits.json"
    plan = vm.Panel.model_validate_json(path.read_bytes())
    assert len(list(plan.order())) == 80
    assert plan.settings(2800, "both", {})["conduct"] == "visit_late"
    for changes in (dict(channels="meeting"), dict(conduct="standard"), dict(silent=True)):
        raw = plan.model_dump()
        raw["arms"]["visit"].update(changes)
        with pytest.raises(ValueError, match="visits"):
            vm.Panel.model_validate(raw)
    raw = plan.model_dump()
    for arm in raw["arms"].values():
        arm["trade_cycle"] = False
    with pytest.raises(ValueError, match="visits"):
        vm.Panel.model_validate(raw)
