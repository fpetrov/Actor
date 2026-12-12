"""Measure local interpretation one turn at a time. Uses authored public examples only."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import shutil
import sys
import time

from actor_research import artifacts as files, intent_heads as heads, intents, phrasing, qwen, reader, stats
from actor_vigil import dialogue, requests


def trials(data):
    training = phrasing.corpus(data)
    seen = {phrasing.clean(e.words) for rows in training.values() for e in rows}
    table = (data / "travellers.tsv").read_text(encoding="utf-8").splitlines()
    if len(table) != 145 or len(set(table)) != len(table):
        raise ValueError("Expected a complete transfer set")
    rows = [phrasing.Example(*line.split("\t")) for line in table[1:]]
    if (Counter((r.lang, r.target) for r in rows) != Counter(
            {(lang, label): 4 if label != "unknown" else 36
             for lang in phrasing.LANGUAGES for label in phrasing.LABELS})
            or any(phrasing.clean(r.words) in seen or len(r.words) > 80
                   or not phrasing.printable(r.words) for r in rows)):
        raise ValueError("Overlapping, unsupported or unbalanced transfer examples")
    return training, rows


def compare(rows, votes, single):
    if not len(rows) == len(single) == len(votes):
        raise ValueError("One decision per example is required")
    grammar = phrasing.grammar(rows)
    batch = [reader.decide(row, e.words) for row, e in zip(votes, rows, strict=True)]
    one = [reader.decide(row, e.words) for row, e in zip(single, rows, strict=True)]
    more = [requests.expansion(e.words) for e in rows]
    patterns = [n.intent if n else "unknown" for n in more]
    actions = {}
    for key, layers in (("original", []), ("expanded", [patterns]),
                        ("qwen", [one]), ("both", [patterns, one])):
        guesses = [next((a[i] for a in (grammar, *layers) if a[i] != "unknown"), "unknown")
                   for i in range(len(rows))]
        calls = sum(b == "unknown" and (key != "both" or p == "unknown")
                    and reader.candidates(e.words) for e, b, p in zip(rows, grammar, patterns, strict=True))
        actions[key] = {"calls": calls if key in ("both", "qwen") else 0,
                        **intents.separate(list(zip(rows, guesses, strict=True)))}
    return stats.rounded(dict(arms=actions, different=sum(a != b for a, b in zip(batch, one, strict=True))))


def run(args):
    training, cases = trials(args.data)
    cfg = dict(study="vigil.travellers.v1", device=args.device, encoder=qwen.REVISION,
               readouts=args.weights is not None, cutoffs=reader.CUTOFFS, seeds=heads.SEEDS,
               data={k: files.checksum(args.data / f"{k}.tsv") for k in (*phrasing.SIZES, "travellers")})
    if args.replay:
        manifest = files.verify(args.replay)
        original = files.read_json(args.replay / "config.json")
        if not {"votes.json", "report.json"} <= manifest["files_sha256"].keys():
            raise ValueError("Incomplete transfer replay")
        cfg.update(device=original["device"], readouts=original["readouts"])
        if files.digest(cfg) != files.digest(original):
            raise ValueError("Transfer protocol changed")
        votes = files.read_json(args.replay / "votes.json")
        run = files.Run(args.output, cfg)
        profile = None
    else:
        run = files.Run(args.output, cfg)
        heads.setup()
        start = time.perf_counter()
        model = reader.Reader(args.local, args.device)
        loaded = time.perf_counter()
        public = run.path / "heads.safetensors"
        if args.weights:
            if args.weights.is_symlink() or args.weights.stat().st_size > 140_000:
                raise ValueError("Unexpected readout file")
            shutil.copyfile(args.weights, public)
        else:
            model.fit(training["train"])
            model.save(public)
        model.restore(public)
        ready = time.perf_counter()
        # Test that the retrained readouts and their cutoffs are the same
        # ones that produced the first frozen report. CPU quantisation can
        # cause small numeric differences when using prior MPS readouts.
        if args.reference:
            files.verify(args.reference)
            expected = files.read_json(args.reference / "votes.json")
            _, misses = intents.prepare(training)
            direct = model.votes([e.words for _, _, e in misses])
            for i, seed in enumerate(heads.SEEDS):
                column = [v[i] for v in direct]
                if column != expected[f"qwen_probe_{seed}"]:
                    raise ValueError("Fitted Qwen readout drifted from v1")
                calibrated = intents.cutoff((e, *intents.decode(v)) for (key, _, e), v in
                                            zip(misses, column, strict=True) if key == "calibrate")
                if calibrated != reader.CUTOFFS[i]:
                    raise ValueError("Unexpected readout cutoff")
        model("Please walk with me")
        batch = model.votes([e.words for e in cases])
        latency, one = [], []
        for e in cases:
            t = time.perf_counter_ns()
            decision = model.votes([e.words])[0]
            reader.decide(decision, e.words)
            latency.append((time.perf_counter_ns() - t) / 1e6)
            one.append(decision)
        votes = dict(batched=batch, single=one)
        latency.sort()
        profile = dict(load_s=loaded-start, fit_and_restore_s=ready-loaded, threads=2,
                       turns=len(latency), p50_ms=latency[len(latency)//2],
                       p95_ms=latency[int(.95 * len(latency))], max_ms=max(latency),
                       within_250ms=sum(ms <= 250 for ms in latency))
    result = dict(config_sha256=run.config, **compare(cases, votes["batched"], votes["single"]))
    if args.replay and result != files.read_json(args.replay / "report.json"):
        raise ValueError("Stored verdicts did not reproduce")
    files.save(run.path / "votes.json", votes)
    run.finish(result, [sys.modules[__name__], files, heads, intents, phrasing, reader, qwen,
                        stats, dialogue, requests], timing=profile)
    files.verify(run.path)
    print({k: v["total"]["correct"] for k, v in result["arms"].items()}, profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--reference", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--replay", type=Path)
    mode.add_argument("--local", type=Path)
    args = parser.parse_args()
    if args.replay and (args.weights or args.reference):
        parser.error("No inference inputs on replay")
    run(args)
