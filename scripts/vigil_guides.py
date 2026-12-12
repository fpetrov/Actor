"""Attach data-only policies to new rooms, or fit from finished exploration rooms."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_autonomy import learning
from actor_research import artifacts as files, conversations, strategy
from actor_vigil import counsel, social_learning as learn

TEACHERS = ("terra_low", "sol_low", "astra_low", "qwen")


class Bundle:
    """No transcripts or study seeds enter a policy factory."""
    def __init__(self, mode, *, decisions=None, fitted=None, test=(), build=None):
        self.mode, self.model, self.teachers = mode, None, {}
        self.identity = {"guide": mode}
        if mode in {"q", "hybrid"}:
            if fitted is None or not test:
                raise ValueError("Require fitted training artifact and test seeds")
            meta = files.verify(fitted)
            if "values.json" not in meta["files_sha256"]:
                raise ValueError("Missing checksummed policy")
            cfg = files.read_json(fitted / "config.json")
            if (cfg["study"] != "vigil.fit.social.v1" or cfg["build"] != build
                    or set(cfg["seeds"]).intersection(test)):
                raise ValueError("Invalid training split or different build")
            self.model = learn.Returns.restore(files.read_json(fitted / "values.json"))
            self.identity["model_sha256"] = meta["files_sha256"]["values.json"]
            self.identity["fit_sha256"] = meta["config_sha256"]
        required = TEACHERS if mode in {"ensemble", "hybrid"} else () if mode in learn.MODES else (mode,)
        if required:
            if decisions is None:
                raise ValueError("Supply a verified language record")
            self.teachers = {name: strategy.load(decisions, name) for name in required}
            self.identity["policies_sha256"] = files.digest(self.teachers)
            self.identity["prompts_sha256"] = files.verify(decisions)["config_sha256"]

    def seat(self, index, position):
        # Independent of the authority seed, hidden role and any other player's trace.
        return learn.policy(self.mode, stream=123731 + index * 8 + position,
                            teachers=self.teachers, model=self.model)


def fit(root, output):
    manifest = files.verify(root)
    cfg = files.read_json(root / "config.json")
    if (cfg["study"] != "vigil.social.v2" or cfg.get("strategy") != {"guide": "explore"}
            or cfg["channels"] != "personal" or cfg["silent"] or not cfg["convene"] or not cfg["renew"]
            or cfg["memory"] != "evidence" or not 2 <= len(cfg["seeds"]) == len(set(cfg["seeds"])) <= 48):
        raise ValueError("Fit only the specified randomized full-channel exploration arm")
    games, matches, counts = [], [], Counter()
    for seed in cfg["seeds"]:
        names = f"private-{seed}.json", f"match-{seed}.json"
        if not set(names) <= manifest["files_sha256"].keys():
            raise ValueError("No verified private exploration trajectory")
        players, match = (files.read_json(root / n, 16_000_000) for n in names)
        if len(players) != cfg["seats"] or match["seed"] != seed:
            raise ValueError("Mismatched training room")
        grade = conversations.grade(players)
        if (any(match[k] != grade[k] for k in grade)
                or match["winner"] != players[0]["summary"]["result"]):
            raise ValueError("Unverified training return")
        matches.append(match)
        culprit = next(p["ref"] for p in players if p["summary"]["role"] != "villager")
        room = [learn.trajectory(p, culprit) for p in players]
        games.append(room)
        for seat in room:
            counts.update(sample.key for sample in seat)
    if not counts or files.read_json(root / "report.json") != dict(study=cfg["study"],
            config_sha256=manifest["config_sha256"], **conversations.summary(matches)):
        raise ValueError("Invalid or empty training set")
    model = learn.Returns().fit(games)
    state = model.export()
    if learn.Returns.restore(state).export() != state:
        raise ValueError("Training checkpoint lost data")
    run = files.Run(output, {"study": "vigil.fit.social.v1", "build": cfg["build"], "seeds": cfg["seeds"],
                            "seats": cfg["seats"], "input_manifest": files.checksum(root / "manifest.json")})
    files.save(output / "values.json", state)
    run.finish({"config_sha256": run.config, "decisions": sum(counts.values()), "opportunities": counts,
                "supported": {key: len(model.model.scores(key, s.actions))
                              for key, s in counsel.SITUATIONS.items()},
                "summary": conversations.summary(matches)},
               [sys.modules[__name__], learn, learning, counsel, conversations, files])
    files.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    a = parser.parse_args()
    fit(a.train, a.output)
