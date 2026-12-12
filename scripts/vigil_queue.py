"""Repeat four simultaneous local decisions under a fixed 900 ms deadline."""
from __future__ import annotations

import argparse
from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import sys

from actor_autonomy import inference
from actor_research import artifacts, cognition, live, providers, qwen, stats, strategy
from actor_vigil import counsel
import vigil_local


ORDER = ("cpu", "mps", "mps", "cpu", "mps", "cpu", "cpu", "mps")
MODES = ("direct", "cycle")
LIMIT = 0.90
REFERENCE = Path(__file__).resolve().parents[1] / "docs/research/results/counsel-v1"


def config(torch, transformers):
    reference = artifacts.verify(REFERENCE)
    return dict(study="vigil.local.queue.v1", order=list(ORDER), model=qwen.REVISION,
                torch=torch, transformers=transformers, inputs=list(vigil_local.CASES),
                deadline=LIMIT, threads=2, strategy=reference["config_sha256"],
                answers=reference["files_sha256"]["answers.json"])


def measure(path, output, data):
    root = output.with_name(output.name + "-processes")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows, signature = [], None
    for index, device in enumerate(ORDER):
        folder = root / f"{index}-{device}"
        subprocess.run([sys.executable, vigil_local.__file__, "--device", device, "--local", path,
                        "--decisions", REFERENCE, "--output", folder], check=True, timeout=240,
                       env=dict(os.environ, HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false",
                                OMP_NUM_THREADS="2"))
        manifest = artifacts.verify(folder)
        source = manifest["source_sha256"]
        if signature is None:
            signature = source
        if (source != signature or source["__main__"] != artifacts.checksum(vigil_local.__file__)
                or any(source[m.__name__] != artifacts.checksum(m.__file__) for m in SOURCES)):
            raise ValueError("Measurement code changed")
        cfg = artifacts.read_json(folder / "config.json")
        report = artifacts.read_json(folder / "report.json")
        if (cfg.get("device") != device or cfg["precision"] != ("fp16" if device == "mps" else "fp32")
                or cfg["turns"] != 4 or cfg["revision"] != data["model"]
                or any(cfg[k] != data[k] for k in ("deadline", "threads", "answers", "strategy",
                                                    "torch", "transformers"))
                or report["config_sha256"] != manifest["config_sha256"]):
            raise ValueError("Unexpected local conditions")
        rows.append(dict(device=device, report=report, source=artifacts.checksum(folder / "manifest.json")))
        print(index + 1, device, report["load"], report["direct"]["before_deadline"],
              report["cycle"]["before_deadline"], flush=True)
    return rows


def times(row):
    positions, counts = row["response"], row["usage"]
    if (len(positions) != 4 or sorted(positions) != positions
            or any(type(t) not in (int, float) or not 0 < t <= row["elapsed"] <= 240 for t in positions)
            or any(counts[k] != 4 for k in ("computed", "scheduled", "peak"))
            or counts["total_tokens"] != counts["input_tokens"] or not 0 < counts["input_tokens"] <= 24576
            or counts["output_tokens"] or counts["cached_input_tokens"]
            or set(row["answers"]) != set(vigil_local.CASES)
            or any(v not in vigil_local.cue(k).options for k, v in row["answers"].items())):
        raise ValueError("Incomplete or inconsistent decision burst")
    return positions


def summarize(rows):
    if ([r["device"] for r in rows] != list(ORDER)
            or len({r["source"] for r in rows}) != len(ORDER)):
        raise ValueError("Expected eight distinct launches in the registered order")
    summary = {}
    for device in sorted(set(ORDER)):
        samples = [r["report"] for r in rows if r["device"] == device]
        cold = [times(r["cold"])[-1] for r in samples]
        summary[device] = {"load_s": [r["load"] for r in samples], "cold_group_s": cold,
            "matching_reference": [r["diagnostics"]["same_total"] for r in samples],
            "matching_strategies": [r["diagnostics"]["same_strategies"] for r in samples]}
        for key in MODES:
            rounds = [r[key]["runs"] for r in samples]
            if any(len(turns) != 4 for turns in rounds):
                raise ValueError("Expected four rotated bursts per mode")
            groups = [row for turns in rounds for row in turns]
            delays = [times(g) for g in groups]
            all_delays = [t for ts in delays for t in ts]
            summary[device][key] = {
                "n": len(all_delays), "p50_s": stats.quantile(all_delays, .5),
                "p95_s": stats.quantile(all_delays, .95),
                "on_time": sum(t <= LIMIT for t in all_delays),
                "by_slot": [sum(ts[i] <= LIMIT for ts in delays) for i in range(4)],
                "by_launch": [sum(t <= LIMIT for g in turns for t in times(g)) for turns in rounds],
                "tokens": sum(g["usage"]["input_tokens"] for g in groups),
                "distinct_answer_sets": len({artifacts.digest(g["answers"]) for g in groups})}
    for key in MODES:
        comparison = [x["answers"][k] == y["answers"][k]
                      for a, b in zip(rows[::2], rows[1::2], strict=True)
                      for x, y in zip(a["report"][key]["runs"], b["report"][key]["runs"], strict=True)
                      for k in vigil_local.CASES]
        summary[key + "_same"] = sum(comparison)
    return stats.rounded(summary)


SOURCES = (live, providers, strategy, inference, counsel, artifacts, stats, qwen, cognition)


def execute(output, local=None, replay=None):
    if (local is None) == (replay is None):
        raise ValueError("Supply local weights or replay a verified measurement")
    if replay is None:
        data = config(version("torch"), version("transformers"))
    else:
        manifest = artifacts.verify(replay)
        data = artifacts.read_json(replay / "config.json")
        if "rows.json" not in manifest["files_sha256"] or data != config(data["torch"], data["transformers"]):
            raise ValueError("Unexpected reference or experiment conditions")
    run = artifacts.Run(output, data)
    rows = measure(local, output, data) if local else artifacts.read_json(replay / "rows.json")
    report = dict(config_sha256=run.config, devices=summarize(rows))
    if replay and artifacts.read_json(replay / "report.json") != report:
        raise ValueError("Recorded queue summary disagrees")
    artifacts.save(output / "rows.json", rows)
    run.finish(report, [sys.modules[__name__], vigil_local, *SOURCES])
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    execute(**vars(parser.parse_args()))
