"""Recheck the 16 exploratory aid watches separately from held-out decisions."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_research import artifacts as files, care, conversations


def run(root, output):
    meta = files.verify(root)
    cfg = files.read_json(root / "config.json")
    if (cfg["seeds"] != list(range(800, 824)) or cfg["seats"] != 4 or cfg["channels"] != "personal"
            or cfg["silent"] or cfg.get("strategy") != {"guide": "explore"}):
        raise ValueError("Expected the exploratory social series")
    blocks, total = {}, Counter()
    for seed in cfg["seeds"][:16]:
        names = f"private-{seed}.json", f"match-{seed}.json"
        if not set(names) <= meta["files_sha256"].keys():
            raise ValueError("Missing private trajectories")
        players, match = (files.read_json(root / n, 16_000_000) for n in names)
        grade = conversations.grade(players)
        if (len(players) != 4 or match["seed"] != seed or any(match[k] != grade[k] for k in grade)
                or match["winner"] != players[0]["summary"]["result"]):
            raise ValueError("Unverifiable watch")
        row = care.counts(players, strict=False)
        total.update(row)
        blocks[str(seed)] = row
    out = files.Run(output, dict(study="vigil.approaches.v1", seeds=cfg["seeds"][:16], revisions=care.WINDOW,
                                  source=files.checksum(root / "manifest.json")))
    out.finish(dict(config_sha256=out.config, counts=total, blocks=blocks),
               [sys.modules[__name__], care, conversations, files])
    files.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.train, args.output)
