"""Bilingual, offline reformulation benchmark. No transcripts are needed for replay."""
from __future__ import annotations

from collections import Counter
from importlib.metadata import version
import math
from pathlib import Path
import sys
import time

from actor_vigil import dialogue

from . import artifacts as files, intent_heads as heads, phrasing as text, qwen, stats

SPEC = "vigil.language.v1"
SCALE = 1_000_000


def encode(predictions):
    encoded = []
    for name, confidence in predictions:
        if name not in text.LABELS or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("Invalid fallback prediction")
        encoded.append([text.LABELS.index(name), round(confidence * SCALE)])
    return encoded


def decode(row):
    if (type(row) is not list or len(row) != 2 or not all(type(x) is int for x in row)
            or not 0 <= row[0] < len(text.LABELS) or not 0 <= row[1] <= SCALE):
        raise ValueError("Invalid bounded prediction")
    return text.LABELS[row[0]], row[1]


def cutoff(samples):
    """Only calibration rows missed by the grammar. An incorrect tie always loses."""
    right, wrong = [], []
    for example, name, confidence in samples:
        if text.eligible(example.words, name):
            (right if name == example.target else wrong).append(confidence)
    boundary = max(wrong, default=-1)
    return min((x for x in right if x > boundary), default=SCALE + 1)


def metrics(rows):
    c = Counter(examples=0, targets=0, activations=0, correct=0, wrong_label=0, false_alarm=0)
    for e, label in rows:
        c["examples"] += 1
        c["targets"] += e.target != "unknown"
        if label == "unknown":
            continue
        c["activations"] += 1
        c["correct"] += label == e.target
        c["wrong_label"] += label != e.target and e.target != "unknown"
        c["false_alarm"] += e.target == "unknown"
    c["precision"] = c["correct"] / c["activations"] if c["activations"] else None
    c["recall"] = c["correct"] / c["targets"] if c["targets"] else None
    return dict(c)


def separate(rows):
    return {"total": metrics(rows), **{
        lang: metrics([(e, label) for e, label in rows if e.lang == lang]) for lang in text.LANGUAGES}}


def prepare(examples):
    raw = {key: samples for key, samples in examples.items() if key != "train"}
    base, misses = {}, []
    for key, rows in raw.items():
        acts = text.grammar(rows)
        base[key] = list(zip(rows, acts, strict=True))
        misses.extend((key, i, e) for i, (e, act) in enumerate(base[key]) if act == "unknown")
        if not all(act in text.LABELS for act in acts):
            raise ValueError("Evidence and named claims are outside this experiment")
    return base, misses


def evaluate(base, misses, records):
    report = {"grammar": {k: separate(v) for k, v in base.items()}}
    for method, votes in records.items():
        if type(votes) is not list or len(votes) != len(misses):
            raise ValueError("Missing or extra fallback prediction")
        rows = [(key, i, e, *decode(row)) for (key, i, e), row in zip(misses, votes, strict=True)]
        threshold = cutoff((e, act, p) for key, _, e, act, p in rows if key == "calibrate")
        report[method] = dict(cutoff=threshold / SCALE if threshold <= SCALE else None)
        for layer in ("raw", "guarded"):
            predictions = {key: list(pairs) for key, pairs in base.items()}
            for key, i, e, label, score in rows:
                if layer == "raw" or score >= threshold and text.eligible(e.words, label):
                    predictions[key][i] = e, label
            report[method][layer] = {k: separate(v) for k, v in predictions.items()}
    return stats.rounded(report)


def lexical(train, words):
    model = text.Sparse(train)
    results, timing = {}, {}
    for name in ("nearest", "centroid"):
        samples = []
        guesses = []
        for phrase in words:
            start = time.perf_counter_ns()
            guesses.append(model.infer(phrase, name == "centroid"))
            samples.append((time.perf_counter_ns() - start) / 1e3)
        samples.sort()
        results[name] = encode(guesses)
        timing[name] = dict(p50_us=samples[len(samples)//2], p95_us=samples[int(len(samples)*.95)])
    return results, timing


def design(folder, misses, mini=False, local=False):
    methods = ["nearest", "centroid"]
    sources = {}
    if mini:
        methods.extend(f"mini_{t}_{s}" for s in heads.SEEDS for t in ("probe", "tune"))
        sources["mini"] = heads.MINILM
    if local:
        methods.extend(f"qwen_probe_{s}" for s in heads.SEEDS)
        sources["qwen"] = qwen.REVISION
    return dict(spec=SPEC, labels=text.LABELS, providers=sources, methods=sorted(methods),
                seeds=heads.SEEDS, batch=heads.BATCH, epochs=heads.EPOCHS,
                scope=files.digest([(k, i, e.words) for k, i, e in misses]),
                inputs={k: files.checksum(folder / f"{k}.tsv") for k in text.SIZES})


def execute(data: Path, output: Path, *, mini=None, local=None, device="cpu", replay=None):
    if output.exists():
        raise FileExistsError("Choose a fresh experiment directory")
    examples = text.corpus(data)
    base, misses = prepare(examples)
    words = [e.words for _, _, e in misses]
    expected = None
    if replay:
        if mini or local:
            raise ValueError("Replay requires no models")
        manifest = files.verify(replay)
        if not {"votes.json", "config.json", "report.json"} <= manifest["files_sha256"].keys():
            raise ValueError("Missing decision evidence")
        original = files.read_json(replay / "config.json")
        cfg = design(data, misses, "mini" in original["providers"], "qwen" in original["providers"])
        if files.digest(cfg) != files.digest(original):
            raise ValueError("Input, question order or model identity changed")
        votes = files.read_json(replay / "votes.json")
        expected = files.read_json(replay / "report.json")
        timing = None
    else:
        cfg = design(data, misses, bool(mini), bool(local))
        votes, timing = lexical(examples["train"], words)
        if mini or local:
            timing["versions"] = {lib: version(lib) for lib in ("torch", "transformers")}
        for tag, folder in (("mini", mini), ("qwen", local)):
            if folder is not None:
                results, timing[tag] = heads.run(examples["train"], words, folder,
                                                  generative=tag == "qwen", device=device)
                votes.update({k: encode(v) for k, v in results.items()})
    if type(votes) is not dict or sorted(votes) != cfg["methods"]:
        raise ValueError("Unexpected comparison set")
    report = dict(config_sha256=files.digest(cfg), queries=len(words), results=evaluate(base, misses, votes))
    if expected is not None and report != expected:
        raise ValueError("Recorded classification results did not reproduce")
    run = files.Run(output, cfg)
    files.save(output / "votes.json", votes)
    run.finish(report, [sys.modules[__name__], text, heads, qwen, files, dialogue, stats], timing=timing)
