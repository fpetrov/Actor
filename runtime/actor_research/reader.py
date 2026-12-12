"""A stateless offline classifier. No access to sessions, identities, roles or actions."""
from __future__ import annotations

from pathlib import Path
import threading

from . import intent_heads as heads, intents, phrasing, qwen

# A separate cutoff per head from the calibration split of vigil.language.v1.
CUTOFFS = (949132, 977890, 978084)
DIM = 1024


def decide(triplet, text):
    """Three votes about just one line. Two sufficiently confident answers must agree."""
    if len(triplet) != len(CUTOFFS):
        raise ValueError("Missing classifier head")
    labels = []
    for prediction, threshold in zip(triplet, CUTOFFS, strict=True):
        label, score = intents.decode(prediction)
        if score >= threshold and phrasing.eligible(text, label):
            if label in labels:
                return label
            labels.append(label)
    return "unknown"


def candidates(text):
    return any(phrasing.eligible(text, name) for name in ("alarm", "ask"))


class Reader:
    """No chat templating or text decoding. One private utterance per inference."""
    def __init__(self, folder: Path, device):
        import torch
        from transformers import AutoTokenizer, Qwen3Model

        qwen.verify(folder)
        if device not in ("cpu", "mps") or device == "mps" and not torch.backends.mps.is_available():
            raise ValueError("Select CPU or local Metal")
        self.device = device
        self.tok = AutoTokenizer.from_pretrained(folder, local_files_only=True, trust_remote_code=False)
        self.tok.padding_side = "right"
        self.encoder = Qwen3Model.from_pretrained(folder, local_files_only=True, use_safetensors=True,
            dtype=torch.float16 if device == "mps" else torch.float32, attn_implementation="eager").to(device).eval()
        self.heads = ()
        self.lock = threading.Lock()

    def vector(self, texts):
        tokens = heads.encode(self.tok, texts, generative=True)
        return heads.representation(self.encoder, tokens, generative=True, device=self.device)

    def fit(self, train):
        x = self.vector([r.words for r in train])
        self.heads = tuple(heads.fit(train, x, seed) for seed in heads.SEEDS)

    def save(self, path):
        from safetensors.torch import save_file
        if len(self.heads) != 3:
            raise ValueError("Fit all heads first")
        save_file({f"{i}.{k}": tensor for i, layer in enumerate(self.heads)
                   for k, tensor in layer.state_dict().items()}, path)

    def restore(self, path):
        import torch
        from safetensors.torch import load
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 140_000:
            raise ValueError("Invalid readout archive")
        tensors = load(path.read_bytes())
        expected = {f"{i}.{k}": dims for i in range(3) for k, dims in (
            ("weight", (len(phrasing.LABELS), DIM)), ("bias", (len(phrasing.LABELS),)))}
        if (expected.keys() != tensors.keys() or any(tuple(t.size()) != expected[k] or t.dtype != torch.float32
                or not torch.isfinite(t).all() for k, t in tensors.items())):
            raise ValueError("Invalid readout weights")
        # Do not disturb global training randomness on loading a classifier.
        layers = []
        for i in range(3):
            with torch.device("meta"):
                head = torch.nn.Linear(DIM, len(phrasing.LABELS))
            head.load_state_dict({k: tensors[f"{i}.{k}"] for k in ("weight", "bias")}, assign=True)
            layers.append(head.eval())
        self.heads = tuple(layers)

    def votes(self, queries):
        if len(self.heads) != 3:
            raise ValueError("No calibrated readout")
        with self.lock:
            x = self.vector(queries)
            raw = [intents.encode(heads.classify(layer, x)) for layer in self.heads]
        return [list(row) for row in zip(*raw, strict=True)]

    def __call__(self, text):
        if not candidates(text):
            return "unknown"
        return decide(self.votes([text])[0], text)
