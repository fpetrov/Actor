from dataclasses import replace
import json

import pytest

torch = pytest.importorskip("torch")

from actor_autonomy.learning import Demonstration, Experience
from actor_autonomy.neural import Example, NeuralPolicy
from actor_research.robustness import Config, corpus


@pytest.fixture(autouse=True)
def one_thread():
    before = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        yield
    finally:
        torch.set_num_threads(before)


def experience(action, reward, label):
    legal = ("a", "b")
    sample = Experience("s", legal, action, 1, 0., status="terminated", outcome=reward)
    return Example((.5, .0), sample, None, Demonstration("s", legal, label, "teacher"))


def net():
    return NeuralPolicy(2, ("a", "b", "c"), seed=1)


def test_supervised_and_measured_targets_disagree_legally():
    examples = [experience("a", -1., "a"), experience("b", 1., "a")]
    state = torch.random.get_rng_state()
    bc, q, blind = net(), net(), net()
    assert torch.equal(state, torch.random.get_rng_state())
    assert bc.choose((.5, 0), ("a",)) is None
    bc.fit(examples, clone_steps=30)
    q.fit(examples, rounds=2)
    blind.fit([replace(e, demonstration=None) for e in examples], rounds=2)
    assert q.export() == blind.export()
    assert bc.choose((.5, 0), ("a", "b")) == "a"
    assert q.choose((.5, 0), ("a", "b")) == "b"
    assert q.choose((.5, 0), ("a",)) == "a"
    restored = NeuralPolicy.restore(json.loads(json.dumps(q.export())))
    assert restored.export() == q.export()
    with pytest.raises(ValueError):
        restored.choose((.5, 0), ("owner",))
    with pytest.raises(ValueError):
        restored.choose((.5, float("nan")), ("a",))


def test_reject_incomplete_examples_and_unsafe_weights():
    e = experience("a", 1., "a")
    cut = replace(e, sample=replace(e.sample, status="truncated", outcome=None))
    model = net()
    with pytest.raises(ValueError):
        replace(e, after=e.features)
    with pytest.raises(ValueError):
        replace(e, demonstration=replace(e.demonstration, key="other"))
    with pytest.raises(ValueError):
        model.fit([cut], rounds=3)
    with pytest.raises(ValueError):
        model.fit([replace(e, demonstration=None)], clone_steps=10)
    with pytest.raises(ValueError):
        model.fit([e], rounds=99)
    assert model.fit([e, cut], clone_steps=3, rounds=1, prior_weight=.3)["skipped"] == 1
    data = model.export()
    data["weights"]["0.bias"][0] = float("nan")
    with pytest.raises(ValueError):
        NeuralPolicy.restore(data)
    with pytest.raises(ValueError):
        NeuralPolicy.restore({**data, "width": 50000})


def test_adapter_aligns_all_joint_contract_intervals():
    examples = corpus(range(20, 25))
    assert all(len(e.features) == 11 for e in examples)
    assert all((e.sample.status == "continue") == (e.after is not None) for e in examples)
    m = NeuralPolicy(11, ("take.oil", "take.bread"), seed=1)
    assert m.fit(examples, rounds=1, steps=3)["intervals"] == len(examples)
    with pytest.raises(ValueError):
        Config.model_validate({"study": "relay.robust.v1", "train_starts": [0, 100],
                               "test_starts": [10, 11], "train_size": 2, "test_size": 3, "draws": 100})
