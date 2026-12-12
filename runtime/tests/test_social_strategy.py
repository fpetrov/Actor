"""No network or credentials. The same frozen choices cross the game boundary."""
from dataclasses import asdict
from pathlib import Path

import pytest

from actor_research import artifacts, cognition, language, providers, strategy
from actor_vigil.counsel import SITUATIONS

CONFIG = Path(__file__).resolve().parents[2] / "experiments/vigil-social/strategy.json"


def answers(cases):
    return {k: cognition.LETTERS[c.target or 0] for k, c in zip(cognition.public_batch(cases), cases, strict=True)}


def test_repeated_claims_and_distinct_responses():
    prior = (("A", "B", True),)
    p = strategy.posterior(prior, (.2, .8))
    assert p == strategy.posterior(prior * 3, (.2, .8))
    assert p["A"] == p["B"] and p["B"] > p["C"]
    multiple = strategy.posterior(prior + (("C", "B", True),), (.2, .8))
    assert multiple["B"] > p["B"]


def test_generated_answers_are_separate_from_ungraded_choices():
    cfg = strategy.Config.model_validate(artifacts.read_json(CONFIG))
    for seed in (0, 1, 3371, 43, 999):
        for probe in cfg.probes[:2] + cfg.probes[-2:]:
            cases = strategy.questionnaire(seed, probe)
            assert len(cases) == 47 and len(artifacts.canonical(cognition.public_batch(cases)).encode()) <= 16384
            assert sum(c.target is not None for c in cases) == 12
            assert {c.options[c.target] for c in cases if c.group == "pivotal"} == {"1/6", "2/6", "4/6", "5/6"}
            for c in cases:
                if c.group == "choice":
                    assert c.target is None and {strategy.decode(c, letter) for letter in
                        cognition.LETTERS[:len(c.options)]} == set(SITUATIONS[c.pair].actions)


async def test_written_policy_replays_with_no_provider_and_fails_on_tamper(tmp_path, monkeypatch):
    cfg = artifacts.read_json(CONFIG)
    cfg["probes"] = [cfg["probes"][-1]]
    folder = tmp_path / "record"
    class Fake:
        def __init__(self, local, *, device, repository):
            assert device == "cpu"
            pass
        def answer(self, cases, style, *, cycle=False):
            return providers.Reply("completed", .25, answers(cases), tools=0)
    monkeypatch.setattr(providers, "LocalChoice", Fake)
    monkeypatch.setattr(language, "version", lambda _: "test")
    report = await strategy.execute(cfg, folder, local=tmp_path)
    assert report["probes"]["qwen_cycle"]["correct"] == 12
    monkeypatch.setattr(providers, "LocalChoice", None)
    assert report == await strategy.execute(cfg, tmp_path / "replay", replay=folder)
    assert set(strategy.load(folder, "qwen_cycle")) == set(SITUATIONS)
    (folder / "policies.json").write_text("{}")
    with pytest.raises(ValueError, match="artifact"):
        strategy.load(folder, "qwen_cycle")


def test_outputs_cannot_inject_actions_or_relabel_a_changed_prompt():
    raw = artifacts.read_json(CONFIG)
    cfg = strategy.Config.model_validate({**raw, "probes": raw["probes"][:1]})
    p = cfg.probes[0]
    cases = strategy.questionnaire(cfg.seed, p)
    data = {p.name: dict(identity=language.identity(cases, p),
                         reply=asdict(providers.Reply("completed", 1., answers(cases), tools=0)))}
    data[p.name]["reply"]["choices"]["q00"] = "announce"
    with pytest.raises(ValueError, match="legal"):
        strategy.evaluate(cfg, data)
    data[p.name]["identity"] = "different"
    with pytest.raises(ValueError, match="Changed"):
        strategy.evaluate(cfg, data)
