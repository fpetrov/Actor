"""Offline probes and supervised fine-tuning. Nothing in this module runs in a guest."""
from __future__ import annotations

from pathlib import Path
import time

from . import qwen
from .artifacts import checksum
from .phrasing import clean, LABELS

MINILM = {
    "config.json": "21f0723a2b49ccaf7ccdd64a78dcc95c6b9c89d2ebf62920592cc8d60d92a248",
    "model.safetensors": "fd10238301587a517815ea573d5923731d768c4ded9e99f972e4b941a77f09ff",
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
    "tokenizer.json": "f17212c38517cfedc9306b57eeffbaf58c4976fcb42e5a87b405f36a7b9a9eb2",
    "tokenizer_config.json": "ccb4eb21a03e1442ee5c3f85431b9c307960a04579942537d74778dc8080a48c",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}
SEEDS = (170, 171, 172)
BATCH = 16
EPOCHS = 12


def verify_mini(folder: Path):
    if {a.name for a in folder.iterdir() if a.name != ".DS_Store"} != set(MINILM):
        raise ValueError("Expected only the bundled MiniLM v7 model files")
    if any((folder / key).is_symlink() or checksum(folder / key) != sha for key, sha in MINILM.items()):
        raise ValueError("Unexpected MiniLM checkpoint or tokenizer")


def setup():
    import torch
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)


def encode(tokenizer, texts, *, generative=False):
    suffix = "\n" if generative else ""
    out = tokenizer([clean(t) + suffix for t in texts], padding=True, return_tensors="pt",
                    truncation=False, add_special_tokens=not generative, return_token_type_ids=False)
    if out["input_ids"].shape[1] > 128:
        raise ValueError("Utterance exceeded the local token budget")
    return out


def window(tokens, indices):
    batch = {k: x[indices] for k, x in tokens.items()}
    length = int(batch["attention_mask"].sum(-1).max())
    return {k: x[:, :length] for k, x in batch.items()}


def features(encoder, batch, device="cpu", generative=False):
    import torch
    if generative:
        result = encoder(**{k: x.to(device) for k, x in batch.items()}, use_cache=False)
        ends = batch["attention_mask"].sum(-1) - 1
        values = result.last_hidden_state.cpu().float()[torch.arange(len(ends)), ends]
    else:
        values = encoder(**batch).pooler_output
    return torch.nn.functional.layer_norm(values, (values.size(1),))


def blocks(n):
    for i in range(0, n, BATCH):
        yield slice(i, i + BATCH)


def representation(encoder, tokens, **options):
    import torch
    encoder.eval()
    with torch.no_grad():
        return torch.cat([features(encoder, window(tokens, span), **options)
                          for span in blocks(tokens["input_ids"].size(0))])


def fit(train, inputs, seed, *, encoder=None, dim=None):
    """Full encoder and frozen probes share head initialisation and minibatch order."""
    import torch
    torch.manual_seed(seed)
    generator = torch.Generator().manual_seed(seed)
    dim = dim if encoder is not None else inputs.size(1)
    head = torch.nn.Linear(dim, len(LABELS))
    groups = [dict(params=head.parameters(), lr=.003)]
    if encoder is not None:
        encoder.train()
        groups.append(dict(params=encoder.parameters(), lr=.00008))
    opt = torch.optim.AdamW(groups, weight_decay=.01)
    labels = torch.tensor([LABELS.index(e.target) for e in train])
    for _ in range(EPOCHS):
        shuffled = torch.randperm(len(train), generator=generator)
        for indices in shuffled.split(BATCH):
            opt.zero_grad(set_to_none=True)
            x = (features(encoder, window(inputs, indices))
                 if encoder is not None else inputs[indices])
            loss = torch.nn.functional.cross_entropy(head(x), labels[indices])
            if not torch.isfinite(loss):
                raise ValueError("Non-finite training loss")
            loss.backward()
            opt.step()
    return head.eval()


def classify(head, vectors):
    import torch
    with torch.no_grad():
        prob, acts = head(vectors).softmax(-1).max(-1)
        if not torch.isfinite(prob).all():
            raise ValueError("Invalid confidence")
        return [(LABELS[i], p) for i, p in zip(acts.tolist(), prob.tolist(), strict=True)]


def run(train, queries, folder, *, generative=False, device="cpu", log=print):
    import torch
    from transformers import AutoTokenizer, BertForSequenceClassification, Qwen3Model
    setup()
    if generative:
        qwen.verify(folder)
        if device not in ("cpu", "mps") or device == "mps" and not torch.backends.mps.is_available():
            raise ValueError("Select an available local device")
    else:
        verify_mini(folder)
        device = "cpu"
    options = dict(local_files_only=True, trust_remote_code=False)
    tok = AutoTokenizer.from_pretrained(folder, **options)
    tok.padding_side = "right"
    model_options = dict(local_files_only=True, use_safetensors=True, attn_implementation="eager")
    def mini():
        return BertForSequenceClassification.from_pretrained(folder, **model_options).bert
    start = time.perf_counter()
    if generative:
        encoder = Qwen3Model.from_pretrained(folder, **model_options,
            dtype=torch.float16 if device == "mps" else torch.float32).to(device)
        prefix = "qwen"
    else:
        encoder = mini()
        prefix = "mini"
    raw = encode(tok, [e.words for e in train], generative=generative)
    test = encode(tok, queries, generative=generative)
    profile = {"load_and_tokenize_s": time.perf_counter() - start,
               "train_tokens": int(raw["attention_mask"].sum()),
               "query_tokens": int(test["attention_mask"].sum()), "device": device}
    profile["unrecognised_tokens"] = sum(int((v["input_ids"] == tok.unk_token_id).sum())
        for v in (raw, test)) if tok.unk_token_id is not None else 0
    start = time.perf_counter()
    frozen = representation(encoder, raw, generative=generative, device=device)
    profile["extract_train_s"] = time.perf_counter() - start
    start = time.perf_counter()
    unseen = representation(encoder, test, generative=generative, device=device)
    profile["extract_query_s"] = time.perf_counter() - start
    del encoder
    results = {}
    for tune in ((False,) if generative else (False, True)):
        for seed in SEEDS:
            tag = f"{prefix}_{'tune' if tune else 'probe'}_{seed}"
            log("Fitting " + tag)
            begin = time.perf_counter()
            if tune:
                encoder = mini()
                head = fit(train, raw, seed, encoder=encoder, dim=encoder.config.hidden_size)
                changed = sum(p.numel() for p in encoder.parameters() if p.requires_grad)
            else:
                head = fit(train, frozen, seed)
                changed = 0
            query = time.perf_counter()
            predictions = classify(head, representation(encoder, test) if tune else unseen)
            results[tag] = predictions
            profile[tag] = {"trainable": changed + sum(p.numel() for p in head.parameters()),
                            "train_s": query - begin, "query_s": time.perf_counter() - query}
            if tune:
                del encoder
    return results, profile
