"""Restricted next-letter readout for the pinned Qwen classifier.

A host may score four independent rows together. Never put another
owner's features in a shared token sequence, conversation or cache.
"""
from __future__ import annotations

from . import cognition, providers, qwen

WIDTH = 192
ROWS = 4
MARGIN = .25


def needs_recheck(values):
    first, second = sorted(values, reverse=True)[:2]
    return first - second <= MARGIN


class Projection(providers.Letters):
    """Read only the permitted one-token letters from the final hidden state.

    Use a single worker with fixed weights. The guarded public method is
    logits(). Single and joint are unguarded instruments for comparison.
    """
    def __init__(self, engine):
        if engine.repository != qwen.REPO:
            raise ValueError("Only the pinned Qwen readout is supported")
        self.engine = engine
        self.device = engine.device
        torch = engine.torch
        output = engine.model.get_output_embeddings()
        if (engine.model.training or type(output) is not torch.nn.Linear or output.bias is not None
                or len(set(engine.ids)) != len(cognition.LETTERS) or len(engine.ids) != len(cognition.LETTERS)):
            raise ValueError("Expected an unbiased frozen readout and distinct label tokens")
        with torch.inference_mode():
            ids = torch.tensor(engine.ids, dtype=torch.long, device=self.device)
            self._letters = output.weight.index_select(0, ids)

    def _read(self, tokens, cases, **kwargs):
        torch = self.engine.torch
        state = self.engine.model.base_model(input_ids=tokens, use_cache=False, **kwargs)
        values = torch.nn.functional.linear(state.last_hidden_state[:, -1, :], self._letters)
        if values.shape != (len(cases), len(cognition.LETTERS)) or not torch.isfinite(values).all():
            raise ValueError("Invalid local label scores")
        return [row[:len(case.options)] for row, case in zip(values.tolist(), cases, strict=True)]

    def single(self, case, style):
        with self.engine.torch.inference_mode():
            ids = self.engine.encode(style, case)
            return self._read(ids.to(self.device), [case])[0], int(ids.shape[1])

    def joint(self, cases, style):
        if len(cases) != ROWS:
            raise ValueError("Use four separate observations")
        torch = self.engine.torch
        with torch.inference_mode():
            rows = [self.engine.encode(style, case) for case in cases]
            lengths = [int(x.shape[1]) for x in rows]
            if any(not 1 <= n <= WIDTH for n in lengths):
                raise ValueError("Each observation must fit the fixed row budget")
            ids = torch.zeros((ROWS, WIDTH), dtype=torch.long)
            mask = torch.zeros_like(ids)
            for i, (row, n) in enumerate(zip(rows, lengths, strict=True)):
                ids[i, -n:] = row[0]
                mask[i, -n:] = 1
            positions = (mask.cumsum(-1) - 1).clamp(min=0)
            scores = self._read(ids.to(self.device), cases, attention_mask=mask.to(self.device),
                                position_ids=positions.to(self.device))
            return list(zip(scores, lengths, strict=True))

    def guard(self, case, style, values, size):
        if needs_recheck(values):
            full, actual = self.engine.logits(case, style)
            if actual != size:
                raise ValueError("The full prompt must match its projected token count")
            return full, 2 * size
        return values, size

    def logits(self, case, style):
        return self.guard(case, style, *self.single(case, style))
