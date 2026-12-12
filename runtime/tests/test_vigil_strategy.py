"""Offline strategy files contain only finite choices and numerical returns."""
import json

import pytest

from actor_autonomy.learning import Experience
from actor_runtime.brains import BrainRegistry
from actor_runtime.errors import ActorError
from actor_vigil import strategy
from actor_vigil.counsel import SITUATIONS
from actor_vigil.social_learning import Returns


def volunteers():
    return {"teacher": {k: s.actions[-1] for k, s in SITUATIONS.items()}}


def options():
    def row(name, reward):
        return Experience("ask", SITUATIONS["ask"].actions, name, 1, 0., status="terminated", outcome=reward)
    game = [[row("ask", 1)], [row("silence", -1)]]
    return dict(mode="hybrid", memory="mixture", conduct="combined", teachers=volunteers(),
                values=Returns().fit([game, game]).export(),
                sources={"language": "f" * 64, "experience": "b" * 64})


def test_reloaded_profiles_use_fresh_memories_and_supported_q_then_teacher(tmp_path):
    profile = strategy.build(**options())
    path = tmp_path / "agent.json"
    path.write_bytes(profile.encode())
    restored = strategy.load(path)
    assert profile == restored and restored.encode() == path.read_bytes()
    a, b = restored.open(), restored.open()
    assert a.select is not b.select and a.partners is not b.partners and a.memory == "mixture"
    assert a.select.select("ask", ("ask", "silence"), "silence", 1) == "ask"
    choices = SITUATIONS["vote_one"].actions
    assert a.select.select("vote_one", choices, choices[0], 2) == choices[-1]
    assert a.select.select("vote_one", choices[:1], choices[0], 3) is None
    assert a.strategy_sources == {"ensemble": 1, "q": 1}
    assert b.strategy_sources == {} and not b.select.decisions
    assert strategy.build(mode="rules").open().select is None


@pytest.mark.parametrize("change", [
    {"mode": "live"}, {"mode": "rules"}, {"teachers": {}}, {"memory": "all"},
    {"conduct": "execute"}, {"sources": {"experience": "a"*64}}, {"values": None},
    {"teachers": {"teacher": {"ask": "unknown"}}}, {"values": {"source": "untrusted"}},
])
def test_reject_inconsistent_profiles(change):
    with pytest.raises(ValueError):
        strategy.build(**{**options(), **change})


def test_incomplete_q_export_is_rejected():
    args = options()
    args["values"]["model"]["rows"].pop()
    with pytest.raises(ValueError, match="Incomplete"):
        strategy.build(**args)


def test_loader_limits_size_duplicate_fields_and_redacts_failure(tmp_path):
    name = tmp_path / "not-secret-in-report.json"
    profile = strategy.build(**options())
    changed = json.loads(profile.encode())
    changed["settings"]["memory"] = "recent"
    malformed = json.loads(profile.encode())
    malformed["settings"]["values"]["support"] = ["x"]
    malformed["sha256"] = strategy.fingerprint(malformed["settings"])
    for data in (b"x" * (strategy.MAX_BYTES + 1), b"\xff", b'{"a":1,"a":1}', b'{"log":"SAMPLE"}',
                 json.dumps(changed).encode(), json.dumps(malformed).encode()):
        name.write_bytes(data)
        with pytest.raises(ValueError, match="valid local"):
            strategy.load(name)
    with pytest.raises(ActorError) as refused:
        BrainRegistry.discover().create("vigil-company", model=str(name))
    assert refused.value.code == "vigil_strategy_invalid"
    assert str(name) not in str(refused.value)


def test_limit_opening_to_six_bounded_choices_and_require_provenance():
    opts = options()
    original = strategy.build(**opts)
    assert json.loads(original.encode())["settings"]["spec"] == "vigil.strategy.v1"
    profile = strategy.build(**{**opts, "first_jobs": ["provision"] * 6,
                               "sources": {**opts["sources"], "opening": "c" * 64}})
    assert profile.sha256 != original.sha256
    a, b = profile.open(), profile.open()
    a.first_job.record(None)
    assert not b.first_job.decided
    with pytest.raises(ValueError):
        strategy.build(mode="rules", first_jobs=["order"] * 6)
    for bad in ([], [None] * 6, ["order"] * 7, ["order"] * 5 + ["say"]):
        with pytest.raises(ValueError):
            strategy.build(mode="rules", first_jobs=bad, sources={"opening": "c" * 64})


def test_group_demo_is_role_independent_and_never_shares_a_perspective():
    demo = strategy.varied(8)
    assert len({p.sha256 for p in demo}) == 8
    for n in range(1, 9):
        assert strategy.varied(n) == demo[:n]
    for bad in (0, 9, True, 1.5, "4"):
        with pytest.raises(ValueError):
            strategy.varied(bad)
    registry = BrainRegistry.discover()
    agents = [registry.create("vigil-company", model=p) for p in demo]
    views = [a.new_perspective() for a in agents]
    assert [v.conduct for v in views[:4]] == ["sharing", "sharing", "frugal", "combined"]
    assert views[0].memory != views[1].memory
    assert views[0].exchanges is not views[1].exchanges
    assert views[0].exchanges is not agents[0].new_perspective().exchanges
    for p, brain in zip(demo, agents):
        assert brain.strategy_id == p.sha256


@pytest.mark.parametrize("clarify", ["off", "passing", "pause"])
@pytest.mark.parametrize("opening", [True, False])
def test_portable_clarification_controls_are_explicit_and_orthogonal_to_opening(tmp_path, clarify, opening):
    opts = options()
    if opening:
        opts.update(first_jobs=["order"] * 6, sources={**opts["sources"], "opening": "d" * 64})
    original = strategy.build(**opts)
    assert json.loads(original.encode())["settings"]["spec"] == ("vigil.strategy.v2" if opening else "vigil.strategy.v1")
    assert original.open().clarify == "passing"
    profile = strategy.build(clarify=clarify, **opts)
    assert json.loads(profile.encode())["settings"]["spec"] == "vigil.strategy.v3"
    path = tmp_path / "listening.json"
    path.write_bytes(profile.encode())
    brain = BrainRegistry.discover().create("vigil-company", model=str(path))
    owner, peer = brain.new_perspective(), brain.new_perspective()
    assert profile.sha256 != original.sha256 and brain.strategy_id == profile.sha256
    assert owner.clarify == peer.clarify == clarify
    assert owner is not peer and owner.strategy_sources is not peer.strategy_sources
    assert (getattr(owner, "first_job", None) is not None) == opening
    if opening:
        owner.first_job.record(None)
        assert not peer.first_job.decided


@pytest.mark.parametrize("bad", ["wait", "pause!", True, 1, None, [], {}])
def test_reject_unknown_setting_even_with_recomputed_profile_digest(bad):
    body = json.loads(strategy.build(mode="rules", clarify="pause").encode())["settings"]
    for update in ({"clarify": bad}, {"spec": "vigil.strategy.v1"}, {"first_jobs": ["order"] * 6}):
        changed = {**body, **update}
        with pytest.raises(ValueError):
            strategy.Profile(strategy.fingerprint(changed), strategy.canonical(changed))
