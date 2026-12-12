"""The only reusable tokens must have been computed without a question."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from actor_research import prefix
from actor_research.cognition import Case


class Tokens(tuple):
    @property
    def shape(self):
        return 1, len(self)

    def __getitem__(self, key):
        if isinstance(key, tuple):
            return Tokens(tuple.__getitem__(self, key[1]))
        return tuple.__getitem__(self, key)


CASE = Case("choice", "First", ("yes", "no", "later"), None)
LATER = Case("choice", "Second", ("here", "there"), None)


class Engine:
    device = "cpu"
    torch = SimpleNamespace(inference_mode=nullcontext, equal=lambda a, b: a == b)
    corrupt = fail = False

    def encode(self, style, case=None):
        system = (1, 2, 3) if style == "evidence" else (2, 3)
        if case is None:
            return Tokens(system)
        return Tokens((system if not self.corrupt else (0,)) + (91 if case == CASE else 48, 49))

    def scores(self, tokens, size, *, past):
        assert past in ([1, 2, 3], [2, 3])
        past.extend(tokens)
        if self.fail:
            raise ValueError("Interrupted forward")
        return list(range(size)) if tokens[0] == 91 else list(reversed(range(size)))


@pytest.fixture()
def engine(monkeypatch):
    seen = []
    monkeypatch.setattr(prefix, "prepare", lambda model, t: seen.append(t) or tuple(t))
    monkeypatch.setattr(prefix, "fork", lambda model, t: list(t))
    return prefix.Reuse(Engine()), seen


def test_private_decisions_cannot_influence_later_questions(engine):
    scorer, seen = engine
    first = scorer.answer([CASE], "evidence")
    assert first.choices == {"q00": "C"} and first.usage["cached_input_tokens"] == 0
    second = scorer.answer([LATER], "evidence")
    assert second.choices == {"q00": "A"}
    assert second.usage == dict(input_tokens=5, cached_input_tokens=3, output_tokens=0, total_tokens=5)
    scorer.engine.fail = True
    with pytest.raises(ValueError, match="Interrupted"):
        scorer.answer([LATER], "evidence")
    scorer.engine.fail = False
    assert scorer.answer([CASE], "evidence").choices == first.choices
    assert scorer.answer([LATER, CASE], "brief").usage["cached_input_tokens"] == 2
    assert seen == [(1, 2, 3), (2, 3)]
    assert all(value == layers for value, layers in scorer._systems.values())


def test_each_order_billed_but_only_the_fixed_header_is_reused(engine):
    scorer, _ = engine
    a = scorer.answer([CASE, LATER], "brief", cycle=True)
    assert a.usage == dict(input_tokens=20, output_tokens=0, total_tokens=20, cached_input_tokens=8)
    b = scorer.answer([CASE, LATER], "brief", cycle=True)
    assert b.usage["cached_input_tokens"] == 10 and b.choices == a.choices


def test_no_fallback_to_a_shared_suffix_or_arbitrary_key(engine):
    scorer, seen = engine
    scorer.engine.corrupt = True
    with pytest.raises(ValueError, match="exactly prefix"):
        scorer.answer([CASE], "evidence")
    with pytest.raises(ValueError, match="public instruction"):
        scorer.answer([CASE], "name")
    assert not scorer._systems and not seen
    scorer.engine.corrupt = False
    scorer.answer([CASE], "brief")
    scorer.engine.corrupt = True
    with pytest.raises(ValueError, match="exactly prefix"):
        scorer.answer([LATER], "brief")


def test_overlapping_calls_keep_their_own_usage(engine):
    scorer, seen = engine
    with ThreadPoolExecutor(max_workers=6) as threads:
        answers = list(threads.map(lambda c: scorer.answer([c], "evidence"), [CASE, LATER] * 16))
    assert [a.choices["q00"] for a in answers] == ["C", "A"] * 16
    assert sorted(a.usage["cached_input_tokens"] for a in answers) == [0] + [3] * 31
    assert len(seen) == 1


def test_real_dynamic_cache_fork_cannot_write_to_public_keys_or_values():
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    config = transformers.Qwen3Config(num_hidden_layers=1)
    base = SimpleNamespace(model=SimpleNamespace(config=config))
    k, v = torch.ones(1, 1, 4, 8), torch.ones(1, 1, 4, 8)
    state = prefix.fork(base, ((k, v),))
    state.layers[0].keys.zero_()
    state.layers[0].values.zero_()
    state.update(k, v, 0)
    fresh = prefix.fork(base, ((k, v),))
    assert state.get_seq_length() == 8 and fresh.get_seq_length() == 4
    assert k.sum() == v.sum() == 32
    assert fresh.layers[0].keys.sum() == fresh.layers[0].values.sum() == 32
