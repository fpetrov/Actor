"""The names in a local comparison select pinned weights only."""
from pathlib import Path
import weakref

import pytest

from actor_research import artifacts, cognition, language, providers, qwen, smol, strategy, usage


def test_model_folders_are_complete_content_addressed_and_cannot_overlay_one_another(tmp_path, monkeypatch):
    path = tmp_path / "model"
    path.mkdir()
    weight = path / "model.safetensors"
    weight.write_bytes(b"abc")
    monkeypatch.setattr(smol, "FILES", {weight.name: (3, artifacts.checksum(weight))})
    smol.verify(path)
    (path / ".DS_Store").touch()
    smol.verify(path)
    with pytest.raises(ValueError):
        qwen.verify(path)
    weight.write_bytes(b"xyz")
    with pytest.raises(ValueError):
        smol.verify(path)
    weight.write_bytes(b"abc")
    (path / "custom.py").touch()
    with pytest.raises(ValueError):
        smol.verify(path)
    bad = tmp_path / "overlay"
    bad.mkdir()
    (bad / weight.name).symlink_to(weight)
    with pytest.raises(ValueError):
        smol.verify(bad)
    with pytest.raises(ValueError):
        providers.LocalModels(tmp_path, ["unsupported"])
    with pytest.raises(ValueError):
        providers.LocalChoice(tmp_path, repository="unsupported")


@pytest.mark.parametrize("repository", [smol.REPO, qwen.REPO])
def test_local_families_cannot_trigger_remote_reasoning(repository):
    assert language.Probe(name="test", model=repository, cycle=True).local
    for name in (repository.lower(), "../" + repository, repository + "-other"):
        with pytest.raises(ValueError):
            language.Probe(name="test", model=name)
    with pytest.raises(ValueError):
        language.Probe(name="test", model=repository, effort="low")


def test_a_single_family_keeps_the_explicit_directory(monkeypatch):
    calls = []
    monkeypatch.setattr(providers, "LocalChoice", lambda path, **options: calls.append((path, options)) or object())
    pool = providers.LocalModels("folder", [smol.REPO, smol.REPO])
    assert pool.select(smol.REPO) is pool.select(smol.REPO)
    assert calls == [(Path("folder"), dict(repository=smol.REPO, device="cpu"))]
    with pytest.raises(ValueError):
        pool.select(qwen.REPO)


async def test_one_model_is_released_before_the_next_family_is_loaded_and_replay_needs_neither(tmp_path, monkeypatch):
    refs, seen = [], []
    class Fake:
        def __init__(self, folder, *, repository, device):
            assert all(ref() is None for ref in refs)
            refs.append(weakref.ref(self))
            self.backref = self  # ML libraries can retain cycles
            assert device == "cpu" and folder == tmp_path / repository.split("/")[1]
            seen.append(repository)

        def answer(self, items, style, *, cycle):
            return providers.Reply("completed", .2, {k: "A" for k in cognition.public_batch(items)},
                  dict(input_tokens=100, cached_input_tokens=0, output_tokens=0, total_tokens=100), 0)

    monkeypatch.setattr(providers, "LocalChoice", Fake)
    monkeypatch.setattr(providers, "discover", None)
    monkeypatch.setattr(language, "version", lambda _: "fixture")
    cfg = dict(study="vigil.counsel.v1", seed=3371, calls=1, token_stop=1, timeout=1, probes=[
        dict(name="first", model=smol.REPO), dict(name="brief", model=smol.REPO, style="brief"),
        dict(name="second", model=qwen.REPO), dict(name="cycle", model=smol.REPO, cycle=True)])
    source = tmp_path / "first"
    report = await strategy.execute(cfg, source, local=tmp_path, allow_remote=True)
    assert seen == [smol.REPO, qwen.REPO, smol.REPO]
    assert artifacts.read_json(source / "sources.json")["local"] == {
        qwen.REPO: qwen.REVISION, smol.REPO: smol.REVISION}
    meters = usage.recorded(source).meters
    assert all(m.local and m.tokens.total_tokens == 100 for m in meters.values())
    assert meters["first"].model == smol.REPO and meters["second"].model == qwen.REPO
    monkeypatch.setattr(providers, "LocalChoice", None)
    assert report == await strategy.execute(cfg, tmp_path / "replayed", replay=source)
