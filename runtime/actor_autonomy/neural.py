"""Optional CPU-only masked MLP for cloning, fitted Q and supervised priors.

This module is imported only when requested. Samples carry ordinary Actor
action names and a game adapter's bounded numeric encoding.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import torch
from torch import nn
from torch.nn import functional as F

from .learning import Credit, Demonstration, Experience, _check_state

Vector = tuple[float, ...]


def _vector(v, width):
    if type(v) is not tuple or len(v) != width or any(
            type(z) not in (float, int) or not -100 <= z <= 100 for z in v):
        raise ValueError("Expected a bounded numeric feature vector")
    return v


@dataclass(frozen=True)
class Example:
    features: Vector
    sample: Experience
    after: Vector | None
    demonstration: Demonstration | None = None

    def __post_init__(self):
        s, d = self.sample, self.demonstration
        if not isinstance(s, Experience) or (s.status == "continue") != (self.after is not None):
            raise ValueError("Expected a measured transition and its observed continuation")
        if d is not None and (not isinstance(d, Demonstration) or (d.key, d.legal) != (s.key, s.legal)):
            raise ValueError("Teacher and actor must share the same decision")


class NeuralPolicy:
    """Two hidden layers. One-step continuation targets are frozen for each round."""
    def __init__(self, width: int, actions: tuple[str, ...], *, seed: int):
        _check_state("catalog", actions)
        if (type(width) is not int or not 1 <= width <= 256
                or type(seed) is not int or not 0 <= seed < 2**53):
            raise ValueError("Invalid neural policy dimensions or seed")
        self.width, self.actions = width, actions
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(seed)
            self.model = nn.Sequential(nn.Linear(width, 32), nn.ReLU(), nn.Linear(32, 32),
                                       nn.ReLU(), nn.Linear(32, len(actions))).cpu()
        self.ready = False

    def mask(self, legal):
        _check_state("mask", legal)
        if not set(legal) <= set(self.actions):
            raise ValueError("Unregistered action")
        return [name in legal for name in self.actions]

    @torch.inference_mode()
    def choose(self, features: Vector, legal: tuple[str, ...]):
        mask = self.mask(legal)
        _vector(features, self.width)
        if not self.ready:
            return None
        scores = self.model(torch.tensor(features, dtype=torch.float32))
        if not torch.isfinite(scores).all():
            return None
        choice = scores.masked_fill(~torch.tensor(mask), -torch.inf).argmax().item()
        return self.actions[choice]

    def fit(self, examples: list[Example], *, credit=Credit(), clone_steps=0,
            rounds=0, steps=20, prior_weight=0.):
        """Full-batch imitation and/or fitted TD regression with optional auxiliary loss.

        Teacher cross-entropy never enters the return. A missing label is free
        of that auxiliary loss, and a cut-off option has no TD row.
        """
        if (not all(type(n) is int for n in (clone_steps, rounds, steps))
                or not 0 <= clone_steps <= 500 or not 0 <= rounds <= 32 or not 1 <= steps <= 100
                or not (clone_steps or rounds) or not 0 <= prior_weight <= 10
                or not isinstance(credit, Credit) or not 1 <= len(examples) <= 65536):
            raise ValueError("Invalid neural training budget")
        batch = [e for e in examples if e.sample.status != "truncated"]
        if not batch:
            raise ValueError("No observed intervals")
        f32 = torch.float32
        x = torch.tensor([_vector(e.features, self.width) for e in batch], dtype=f32)
        mask = torch.tensor([self.mask(e.sample.legal) for e in batch])
        a = torch.tensor([self.actions.index(e.sample.action) for e in batch])
        y = torch.tensor([self.actions.index(e.demonstration.action)
                          if e.demonstration else -100 for e in batch])
        labels = int((y != -100).sum().item())
        if (clone_steps or prior_weight) and not labels:
            raise ValueError("No legal demonstrations for supervision")
        zeros = (0.,) * self.width
        x2 = torch.tensor([_vector(e.after if e.after is not None else zeros, self.width)
                           for e in batch], dtype=f32)
        # Terminal rows use finite logits and zero continuation. Never multiply
        # a fully masked -inf by zero.
        m2 = torch.tensor([self.mask(e.sample.next_legal or self.actions) for e in batch])
        rewards = torch.tensor([credit.target(e.sample) for e in batch], dtype=f32)
        discounts = torch.tensor([credit.gamma ** e.sample.ticks if e.sample.status == "continue" else 0.
                                  for e in batch], dtype=f32)
        self.ready = False
        history = []

        def update(optimizer, loss):
            if not torch.isfinite(loss):
                raise ValueError("Non-finite training loss")
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(self.model.parameters(), 2., error_if_nonfinite=True)
            optimizer.step()

        if clone_steps:
            opt = torch.optim.Adam(self.model.parameters(), lr=.01)
            for _ in range(clone_steps):
                loss = F.cross_entropy(self.model(x).masked_fill(~mask, -torch.inf), y)
                update(opt, loss)
            history.append({"supervised": float(loss.detach())})
        if rounds:
            opt = torch.optim.Adam(self.model.parameters(), lr=.005)
            for _ in range(rounds):
                with torch.no_grad():
                    future = self.model(x2).masked_fill(~m2, -torch.inf).max(dim=1).values
                    target = rewards + discounts * future
                for _ in range(steps):
                    logits = self.model(x)
                    td = F.smooth_l1_loss(logits.gather(1, a[:, None]).flatten(), target)
                    loss = td
                    if prior_weight:
                        loss = loss + prior_weight * F.cross_entropy(logits.masked_fill(~mask, -torch.inf), y)
                    update(opt, loss)
                history.append({"td": float(td.detach()), "objective": float(loss.detach())})
        self.ready = True
        return {"intervals": len(batch), "labels": labels if clone_steps or prior_weight else 0,
                "skipped": len(examples) - len(batch), "steps": clone_steps + rounds * steps,
                "history": history}

    def export(self):
        if not self.ready:
            raise ValueError("Train before exporting a policy")
        return {"spec": "actor.mlp.v1", "width": self.width, "actions": list(self.actions),
                "weights": {k: v.tolist() for k, v in self.model.state_dict().items()}}

    @classmethod
    def restore(cls, data):
        if (type(data) is not dict or set(data) != {"spec", "width", "actions", "weights"}
                or data["spec"] != "actor.mlp.v1" or type(data["actions"]) is not list
                or type(data["weights"]) is not dict):
            raise ValueError("Unknown architecture")
        net = cls(data["width"], tuple(data["actions"]), seed=0)
        params = net.model.state_dict()
        if params.keys() != data["weights"].keys():
            raise ValueError("Wrong parameter set")

        def checked(v, shape):
            if not shape:
                if type(v) not in (float, int) or not math.isfinite(v) or abs(v) > 1e6:
                    raise ValueError("Invalid parameter value")
            elif type(v) is not list or len(v) != shape[0]:
                raise ValueError("Wrong parameter shape")
            else:
                for child in v:
                    checked(child, shape[1:])

        for k, t in params.items():
            value = data["weights"][k]
            checked(value, t.shape)
            params[k] = torch.tensor(value, dtype=t.dtype)
        net.model.load_state_dict(params)
        net.ready = True
        return net
