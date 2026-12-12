"""Reuse only a fixed public instruction in the optional local choice scorer."""
from __future__ import annotations

from dataclasses import replace
from threading import RLock

from . import providers


def prepare(engine, tokens):
    """This function must receive only the system template, never a full turn."""
    with engine.torch.inference_mode():
        state = engine.model.base_model(input_ids=tokens.to(engine.device), use_cache=True)
        return tuple(state.past_key_values)


def fork(engine, layers):
    from transformers import DynamicCache

    # A forward may append to or mutate its cache. Discard the whole copy
    # after one use, including when the call fails partway through.
    return DynamicCache(((k.clone(), v.clone()) for k, v in layers), config=engine.model.config)


class Reuse(providers.Letters):
    """Serialize a local scorer. Neither a seat nor a question can become a cache key."""

    def __init__(self, engine):
        self.engine = engine
        self.device = engine.device
        self._lock = RLock()
        self._systems = {}
        self._reused = 0

    def logits(self, case, style):
        with self._lock, self.engine.torch.inference_mode():
            # Restrict keys to the existing finite names before tokenization.
            if type(style) is not str or style not in providers.SYSTEM or case is None:
                raise ValueError("Unknown public instruction or missing question")
            tokens = self.engine.encode(style, case)
            size = int(tokens.shape[1])
            hit = style in self._systems
            if hit:
                header, layers = self._systems[style]
            else:
                header = self.engine.encode(style)
            length = int(header.shape[1])
            if not 0 < length < size or not self.engine.torch.equal(header, tokens[:, :length]):
                raise ValueError("Public instruction does not exactly prefix the question")
            if not hit:
                layers = prepare(self.engine, header)
                self._systems[style] = header, layers
            scores = self.engine.scores(tokens[:, length:], len(case.options), past=fork(self.engine, layers))
            if hit:
                self._reused += length
            return scores, size

    def answer(self, cases, style, *, cycle=False):
        with self._lock:
            initial = self._reused
            reply = super().answer(cases, style, cycle=cycle)
            usage = dict(reply.usage, cached_input_tokens=self._reused - initial)
            return replace(reply, usage=usage)
