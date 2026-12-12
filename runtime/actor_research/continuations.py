"""Likelihood of bounded, prewritten answer texts. One question per forward cache.

Never generate or decode text. No target index, menu label or neighbouring
question enters a prompt. Ties are broken by the exact text, independently of
how the menu was originally presented.
"""
from __future__ import annotations

from . import providers

INSTRUCTION = (providers.SYSTEM["evidence"] +
               " Give only the short answer. No explanation, tools or external actions.")
METHODS = ("sum", "mean", "gain", "gain_mean")
MAX_OPTION = 16


def encode(engine, question, format_hint, options):
    if (not 2 <= len(options) <= 6 or len(set(options)) != len(options)
            or not question or len(question) > 1024 or not format_hint or len(format_hint) > 128):
        raise ValueError("Bounded question and distinct alternatives required")
    tokenizer = engine.tokenizer
    messages = [{"role": "system", "content": INSTRUCTION},
                {"role": "user", "content": question + " " + format_hint}]
    prefix = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                           enable_thinking=False, return_tensors="pt")
    if not 1 <= prefix.shape[1] <= 1024 - MAX_OPTION:
        raise ValueError("Overlong prompt")
    tails = []
    special = set(tokenizer.all_special_ids)
    for option in options:
        if type(option) is not str or not option.strip() or len(option) > 160:
            raise ValueError("Invalid candidate text")
        tokens = tokenizer.encode(option, add_special_tokens=False)
        if not 1 <= len(tokens) <= MAX_OPTION or special.intersection(tokens) or tokens in tails:
            raise ValueError("Invalid or indistinguishable candidate tokens")
        tails.append(tokens)
    return prefix.to(engine.device), tails


def selected(logits, ids):
    values = logits.gather(-1, ids.unsqueeze(-1)).squeeze(-1)
    return values - logits.logsumexp(dim=-1)


def score(engine, prefix, tails):
    """Exact teacher forcing. Trailing padding never contributes to a score."""
    torch = engine.torch
    from transformers import DynamicCache

    n, width = len(tails), max(map(len, tails))
    device = engine.device
    with torch.inference_mode():
        # One fresh, question-local cache. No additional forward is needed
        # when every candidate is a single token.
        start = engine.model(input_ids=prefix, use_cache=width > 1, logits_to_keep=1)
        ids = torch.tensor([t + [0] * (width - len(t)) for t in tails], device=device)
        first = start.logits[0, -1]
        totals = first[ids[:, 0]] - first.logsumexp(dim=-1)
        if width > 1:
            # Each continuation has its own storage. Pad on the right so
            # unseen suffixes cannot change attended prefix positions.
            def copies(t):
                return t.expand(n, -1, -1, -1).contiguous()
            fork = DynamicCache(((copies(k), copies(v)) for k, v in start.past_key_values),
                                config=engine.model.config)
            logits = engine.model(input_ids=ids[:, :-1], past_key_values=fork, use_cache=False).logits
            valid = torch.arange(1, width, device=device)[None, :] < torch.tensor(
                list(map(len, tails)), device=device)[:, None]
            totals += selected(logits, ids[:, 1:]).masked_fill(~valid, 0.).sum(dim=-1)
        if not torch.isfinite(totals).all():
            raise ValueError("Nonfinite continuation score")
        return totals.tolist()


def independent(engine, prefix, tails):
    """Slow reference. No shared model state, no padding and no cache."""
    torch = engine.torch
    values = []
    with torch.inference_mode():
        for sequence in tails:
            target = torch.tensor([sequence], device=engine.device)
            full = torch.cat((prefix, target[:, :-1]), dim=1)
            logits = engine.model(input_ids=full, use_cache=False, logits_to_keep=len(sequence)).logits
            values.append(selected(logits, target).sum().item())
    return values


def choices(labels, lengths, conditional, neutral):
    """Return semantic indices. 'gain' is domain conditional PMI."""
    width = len(labels)
    if (not 2 <= width <= 6 or len(set(labels)) != width or len(lengths) != width
            or any(type(n) is not int or not 1 <= n <= MAX_OPTION for n in lengths)):
        raise ValueError("Invalid option dimensions")
    for vector in (conditional, neutral):
        if len(vector) != width or any(type(x) not in (int, float) or not -1e4 < x <= 1e-4 for x in vector):
            raise ValueError("Invalid log probability")
    result = {}
    for name in METHODS:
        def key(i):
            value = conditional[i] - (neutral[i] if name.startswith("gain") else 0.)
            return -value / (lengths[i] if name.endswith("mean") else 1), labels[i]
        result[name] = min(range(width), key=key)
    return result


def usage(prefix_size, lengths):
    """Logical billed inputs for a serial implementation vs actual model input positions."""
    n = len(lengths)
    unpadded = sum(lengths) - n
    repeated = (n - 1) * prefix_size
    padding = n * (max(lengths) - 1) - unpadded
    return dict(serial=prefix_size * n + unpadded, shared_prefix=repeated, padding=padding,
                processed=prefix_size + unpadded + padding)
