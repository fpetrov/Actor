import asyncio
from dataclasses import asdict
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from actor_research import artifacts, cognition, guidance, language, providers, qwen, racing

CONFIG = Path(__file__).resolve().parents[2] / "experiments/language/v1.json"


def keys(cases):
    return {key: cognition.LETTERS[c.target or 0]
            for key, c in zip(cognition.public_batch(cases), cases, strict=True)}


def test_generated_items_and_partial_evidence():
    for seed in range(40):
        a, b, c = (cognition.battery(seed, memory=m) for m in ("log", "recent", "ledger"))
        assert keys(a) == keys(b) == keys(c)
        assert 6 == sum(t.missing for t in b)
        assert not any(t.missing for t in a + c)
        assert all(x.question == y.question or y.missing for x, y in zip(a, b))
        result = cognition.grade(a, keys(a))
        assert set(result["groups"]) == set(cognition.ABILITIES)
        assert all(g == {"correct": 2, "total": 2, "missing_evidence": 0} for g in result["groups"].values())
        assert result["attribution_given_awareness"] == {"correct": 2, "total": 2}
        # A wrong belief followed by a correct action is not credited as conditional success.
        wrong = keys(a)
        wrong["q09"] = "B" if wrong["q09"] == "A" else "A"
        assert cognition.grade(a, wrong)["attribution_given_awareness"] == {"correct": 1, "total": 1}


def test_closed_answers_do_not_expose_key_or_accept_arbitrary_text():
    cases = cognition.battery(1, repetitions=1)
    data = cognition.public_batch(cases)
    assert all(type(v) is str for v in data.values())
    assert all("target" not in v for v in data.values())
    schema = cognition.schema(cases)
    assert set(schema["required"]) == set(data) and schema["additionalProperties"] is False
    for answer in ({}, {**keys(cases), "extra": "A"}, *({**keys(cases), "q00": s}
                                                        for s in ("", "AB", "why", None, 1, "C"))):
        with pytest.raises(ValueError):
            cognition.grade(cases, answer)
    with pytest.raises(ValueError):
        cognition.public_batch(cases * 5)


@pytest.mark.parametrize("change", [{"calls": 9}, {"timeout": 500}, {"token_stop": 48001},
                                     {"test": {"start": 91064, "count": 1}},
                                     {"probes": [{"model": qwen.REPO, "name": "a", "effort": "low"}]},
                                     {"probes": [{"model": qwen.REPO, "name": "../escape"}]}])
def test_limits_and_disjoint_splits(change):
    with pytest.raises(ValueError):
        language.Config.model_validate({**artifacts.read_json(CONFIG), **change})


async def test_concurrent_calls_still_respect_the_budget():
    budget = providers.Budget(2, 40, 5)
    catalog = {"m": ["low"]}
    sent = []
    async def send(*args):
        await asyncio.sleep(.01)
        sent.append(args)
        return providers.Reply("completed", .1, {}, {"total_tokens": 25}, 0)
    async def request(model="m", effort="low"):
        return await budget.ask(catalog, model, effort, cognition.battery(12), "brief", send=send)
    assert (await request("no")).status == "unlisted"
    assert (await request(effort="high")).status == "effort_unavailable"
    assert not sent and not budget.used
    outputs = await asyncio.gather(*(request() for _ in range(4)))
    assert len(sent) == budget.used == 2 and budget.spent == 50
    assert [r.status for r in outputs] == ["completed", "completed", "skipped", "skipped"]
    assert outputs[-1].failure == "token_stop"
    assert "lock" not in str(asdict(budget))


@pytest.mark.parametrize("reply,stop", [(providers.Reply("completed", .1, tools=0), "missing_usage"),
                                        (providers.Reply("failed", 1), "provider_failure"),
                                        (providers.Reply("completed", .1, tools=1), "provider_failure")])
async def test_remote_failure_is_not_retried(reply, stop):
    budget = providers.Budget(8, 40, 5)
    async def send(*args):
        return reply
    for _ in range(2):
        await budget.ask({"m": ["low"]}, "m", "low", cognition.battery(12), "brief", send=send)
    assert budget.stop == stop and budget.used == 1


@pytest.mark.parametrize("tools,error", [(0, None), (None, "tool_telemetry"), (1, "tool_telemetry")])
async def test_query_uses_only_validated_leaves_and_closes(tools, error):
    closed = []
    class Fake:
        usage_totals = {"total_tokens": 13}

        def __init__(self, model, effort):
            pass

        async def answer(self, cases, style):
            return SimpleNamespace(output=json.dumps(keys(cases)), tool_calls=tools)

        async def close(self):
            closed.append(1)

    cases = cognition.battery(51)
    reply = await providers.query("m", "low", cases, "brief", 1, factory=Fake)
    assert closed == [1] and reply.failure == error
    assert reply.choices == ({} if error else keys(cases))


def test_balanced_teacher_and_rotated_choices_have_identical_meaning():
    cfg = language.Config.model_validate(artifacts.read_json(CONFIG))
    model = racing.Learner.create()
    guide = guidance.Guide.create(cfg, model)
    assert len(set(map(racing.key, guide.frames))) == 8
    assert sum(racing.bid(f) == "take.oil" for f in guide.frames) == 4
    tasks = guide.tasks
    for options in (tasks, guidance.rotated(tasks)):
        selected, labels = guide.decode(options, keys(options))
        assert selected["critic"] == max(guide.validation,
                   key=lambda n: 2 * guide.validation[n]["win"] + guide.validation[n]["draw"])
        for f in guide.frames:
            assert labels.choose(racing.key(f), f.legal) == racing.bid(f)


async def test_offline_replay_scored_without_remote_or_local_provider(tmp_path, monkeypatch):
    cfg = artifacts.read_json(CONFIG)
    cfg["train"]["count"] = 64
    cfg["test"]["count"] = cfg["validation"]["count"] = 2
    cfg["probes"] = [cfg["probes"][2], cfg["probes"][-1]]
    class Fake:
        def __init__(self, folder, *, device, repository):
            assert device == "cpu" and repository == qwen.REPO

        def answer(self, cases, style, *, cycle):
            return providers.Reply("completed", .01, keys(cases), {"total_tokens": 10}, 0)

    monkeypatch.setattr(providers, "LocalChoice", Fake)
    # The mock has no ML distribution. Capture a deterministic identity for
    # its simulated run and fail if replay queries any local package at all.
    monkeypatch.setattr(language, "version", {"torch": "fixture", "transformers": "fixture"}.__getitem__)
    path = tmp_path / "initial"
    a = await language.execute(cfg, path, local=tmp_path)
    assert a["probes"]["terra_low"]["status"] == "disabled"
    assert a["probes"]["qwen_rotate"]["correct"] == 22
    assert a["races"]["distill_qwen_rotate"] == a["races"]["teacher"]
    monkeypatch.setattr(providers, "LocalChoice", None)
    monkeypatch.setattr(language, "version", lambda name: pytest.fail(f"Offline replay probed {name}"))
    folder = tmp_path / "archive"
    manifest = artifacts.archive(path, folder, include=["answers.json", "sources.json"])
    assert not (folder / "matches.jsonl").exists() and "matches.jsonl" in manifest["omitted_sha256"]
    b = await language.execute(cfg, tmp_path / "replay", replay=folder)
    assert a == b
    assert (path / "matches.jsonl").read_bytes() == (tmp_path / "replay/matches.jsonl").read_bytes()
    with pytest.raises(ValueError):
        await language.execute(cfg, tmp_path / "mixed", replay=path, allow_remote=True)
    with pytest.raises(ValueError):
        await language.execute({**cfg, "seed": 3}, tmp_path / "different", replay=path)
    with pytest.raises(ValueError):
        artifacts.archive(path, tmp_path / "bad", include=["../untracked"])
    manifest["omitted_sha256"]["matches.jsonl"] = "x"
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        await language.execute(cfg, tmp_path / "changed", replay=folder)
    assert not (tmp_path / "changed/manifest.json").exists()


def test_logit_cycle_cancels_additive_label_bias():
    class Biased(providers.LocalChoice):
        def __init__(self):
            pass

        def logits(self, case, style):
            return [10 * i + int(o == "bread") for i, o in enumerate(case.options)], 4
    engine = Biased()
    item = cognition.Case("choice", "Contract?", ("bread", "oil", "fish"), 0)
    for _ in item.options:
        result = engine.answer([item], "brief", cycle=True)
        assert item.correct(result.choices["q00"]) and result.usage["total_tokens"] == 12
        item = guidance.rotated([item])[0]
    with pytest.raises(ValueError):
        language.Probe(name="costly", model="gpt-6-astra", effort="low", cycle=True)


def test_published_input_digests_are_stable():
    folder = CONFIG.parents[2] / "docs/research/results/language-v1"
    s = artifacts.verify(folder)
    cfg = language.Config.model_validate(artifacts.read_json(CONFIG))
    assert artifacts.digest(cfg.model_dump()) == s["config_sha256"]
