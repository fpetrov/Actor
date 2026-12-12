"""No downloads. Exercise the constrained projection against a tiny in-memory readout."""
from types import SimpleNamespace

import pytest

from actor_research import cognition, projection, qwen


def test_recheck_uses_the_two_highest_offered_values():
    assert projection.needs_recheck([0., 2., 1.75])
    assert projection.needs_recheck([1., 1.])
    assert not projection.needs_recheck([.2, -.1, -.6])


def test_unsupported_model_rejected_before_model_access():
    with pytest.raises(ValueError, match="pinned"):
        projection.Projection(SimpleNamespace(repository="other"))


@pytest.fixture
def backend():
    torch = pytest.importorskip("torch")

    class Engine:
        repository = qwen.REPO
        ids = [3, 8, 5, 0, 1, 2]
        device = "cpu"

        def __init__(self):
            self.torch = torch
            self.head = torch.nn.Linear(2, 10, bias=False)
            with torch.no_grad():
                self.head.weight.copy_(torch.arange(20).reshape(10, 2))
            self.model = SimpleNamespace(get_output_embeddings=lambda: self.head, training=False,
                                         base_model=self.trunk)
            self.calls = 0

        def encode(self, style, case):
            return torch.arange(1, len(case.question) + 1).reshape(1, -1)

        def trunk(self, input_ids, use_cache, attention_mask=None, position_ids=None):
            assert not use_cache
            self.calls += 1
            if attention_mask is not None:
                assert input_ids.shape == attention_mask.shape == position_ids.shape == (4, 192)
                assert torch.equal((input_ids != 0).long(), attention_mask)
                assert torch.equal((input_ids - 1).clamp(min=0), position_ids)
            return SimpleNamespace(last_hidden_state=torch.stack((input_ids, input_ids + 1), dim=-1).float())

        def logits(self, case, style):
            return [2., 0.], len(case.question)

    return Engine()


def question(size=3, options=2):
    return cognition.Case("probe", "x" * size, tuple("ABCDEF"[:options]), None)


def test_only_offered_rows_and_private_positions(backend):
    p = projection.Projection(backend)
    batch = [question(i + 3, i + 2) for i in range(4)]
    results = p.joint(batch, "brief")
    assert backend.calls == 1
    assert results == [p.single(c, "brief") for c in batch]
    assert results[0] == ([46., 116.], 3)
    assert p.joint([question(13), batch[0], question(1), question(192)], "brief")[1] == results[0]
    assert p.guard(batch[0], "brief", [1., 1.1], 3) == ([2., 0.], 6)
    assert p.logits(batch[0], "brief") == results[0]
    with pytest.raises(ValueError, match="full prompt"):
        p.guard(batch[0], "brief", [1., 1.1], 4)


def test_future_model_and_row_limits_fail_closed(backend):
    p = projection.Projection(backend)
    with pytest.raises(ValueError, match="four"):
        p.joint([question()], "evidence")
    with pytest.raises(ValueError, match="row budget"):
        p.joint([question(193)] * 4, "evidence")
    assert backend.calls == 0
    backend.model.training = True
    with pytest.raises(ValueError, match="frozen"):
        projection.Projection(backend)
