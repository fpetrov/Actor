"""Attach data-only policies to new rooms, or fit from finished exploration rooms."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
import sys

from actor_autonomy import learning
from actor_research import artifacts as files, conversations, live, prefix, providers, qwen, strategy
from actor_vigil import counsel, social_learning as learn
from actor_vigil.live import LiveSpeaker

TEACHERS = ("terra_low", "sol_low", "astra_low", "qwen")
REUSE = ("live_prefix", "live_prefix_cycle")
LOCAL = ("live", "live_cycle", *REUSE)
TRANSFER = {"transfer_speech": "q_speech", "transfer_ballot": "q_ballot", "transfer_both": "q"}
FITTED = (*learn.Q_MODES, *TRANSFER)
# This intervention tests one historical checkpoint. The ordinary fit/evaluate
# path still requires the same authority binary for both sets of matches.
ORIGIN = "638673b0b9a07e8e8fc6472054f608215b5e5a3e67713629b2f09dc084c3de0a"
WEIGHTS = "fb493d37ed32e7317b3fd76ca77a131e522009ab7e0d5077b093cd42701ea57a"
SITUATIONS = "0ee7947a9bd48a2e5c373ba13553596e0cd622cba08d8d6401646bdf51a32ad1"


def transfer_identity(mode, cfg, meta, target, seats):
    signature = files.digest({key: asdict(s) for key, s in counsel.SITUATIONS.items()})
    if (signature != SITUATIONS or meta["config_sha256"] != ORIGIN
            or meta["files_sha256"]["values.json"] != WEIGHTS or seats != cfg["seats"]
            or not target or not target.get("assembly") or cfg["build"]["assembly"] == target["assembly"]):
        raise ValueError("Transfer requires the fixed checkpoint, masks, seats and a distinct assembly")
    return dict(training_build=cfg["build"], situations_sha256=signature, scope=TRANSFER[mode])


def check_scope(guide, player):
    """No policy proposals, even silent ones, outside the assigned task."""
    mode = TRANSFER.get(guide, guide)
    if mode not in ("q_speech", "q_ballot"):
        return
    excluded = 0
    for choice in player["advice"]:
        if not learn.allowed(choice["key"], tuple(choice["labels"])):
            raise ValueError("Invalid recorded action mask")
        if ("abstain" in choice["labels"]) != (mode == "q_ballot"):
            if choice["action"] is not None:
                raise ValueError("Out-of-scope proposal")
            excluded += 1
    if player["sources"].get("outside_scope", 0) != excluded:
        raise ValueError("Out-of-scope counter mismatch")


def required(mode):
    """Names of one-time language batches shared by all seats of this guide."""
    if mode in {"ensemble", "hybrid"}:
        return TEACHERS
    if mode == "cached":
        return ("qwen",)
    return () if mode is None or mode in LOCAL or mode in learn.MODES or mode in TRANSFER else (mode,)


class CachedSpeaker:
    """Apply the same emergency exclusions and decision cap without runtime inference."""
    def __init__(self, table):
        self.table = table
        self.metrics = Counter()

    def __call__(self, frame, choice):
        cue = LiveSpeaker.cue(frame, choice)
        if cue and self.metrics["accepted"] < 6:
            self.metrics["accepted"] += 1
            return self.table[cue.task]


def model(modes, path, device):
    selected = set(modes).intersection(LOCAL)
    if not selected:
        return None
    if device != "cpu" and selected.intersection(REUSE):
        raise ValueError("Instruction reuse qualified only on CPU")
    if path is None:
        raise ValueError("A live player needs a local Qwen directory")
    engine = providers.LocalChoice(path, device=device)
    # Compile the kernels before joining a room. No player data.
    prompt = strategy.question("supplies", 3371)
    warm = engine.answer([prompt], "evidence")
    print("Local warmup", warm.usage, flush=True)
    return engine


class Bundle:
    """No transcripts or study seeds enter a policy factory."""
    def __init__(self, mode, *, decisions=None, fitted=None, test=(), build=None, seats=None, engine=None):
        self.mode, self.model, self.teachers = mode, None, {}
        self.identity = {"guide": mode}
        self.engine = None
        if mode in LOCAL:
            if engine is None:
                raise ValueError("Missing local inference engine")
            if mode in REUSE and engine.device != "cpu":
                raise ValueError("Instruction reuse qualified only on CPU")
            self.engine = engine
            self.identity.update(device=engine.device, weights=qwen.REVISION, torch=version("torch"),
                                 transformers=version("transformers"), calls=6, deadline=.9, seed=3371)
            return
        if mode in FITTED:
            if fitted is None or not test:
                raise ValueError("Require fitted training artifact and test seeds")
            meta = files.verify(fitted)
            if "values.json" not in meta["files_sha256"]:
                raise ValueError("Missing checksummed policy")
            cfg = files.read_json(fitted / "config.json")
            if (cfg["study"] != "vigil.fit.social.v1" or set(cfg["seeds"]).intersection(test)
                    or mode not in TRANSFER and cfg["build"] != build):
                raise ValueError("Invalid training split or different build")
            if mode in TRANSFER:
                self.identity.update(transfer_identity(mode, cfg, meta, build, seats))
            self.model = learn.Returns.restore(files.read_json(fitted / "values.json"))
            self.identity["model_sha256"] = meta["files_sha256"]["values.json"]
            self.identity["fit_sha256"] = meta["config_sha256"]
        names = required(mode)
        if names:
            if decisions is None:
                raise ValueError("Supply a verified language record")
            self.teachers = {name: strategy.load(decisions, name) for name in names}
            self.identity["policies_sha256"] = files.digest(self.teachers)
            self.identity["prompts_sha256"] = files.verify(decisions)["config_sha256"]

    def seat(self, index, position):
        # Independent of the authority seed, hidden role and any other player's trace.
        return learn.policy(TRANSFER.get(self.mode, self.mode), stream=123731 + index * 8 + position,
                            teachers=self.teachers, model=self.model)

    def worker(self, n):
        if self.engine is not None:
            # Create the public header on the first billed call of each watch.
            # Never share a cache of observed player information.
            scorer = prefix.Reuse(self.engine) if self.mode in REUSE else self.engine
            return live.LocalWorker(scorer, capacity=n, calls=n * 6, cycle=self.mode.endswith("_cycle"))

    def controls(self, index, seat, worker):
        if self.mode == "cached":
            return {"speaker": CachedSpeaker(self.teachers["qwen"])}
        if self.mode in LOCAL:
            return {"speaker": LiveSpeaker(worker, budget=6, timeout=.9)}
        return {"policy": self.seat(index, seat)}


def training(root):
    """Verify the full private source before deriving either weights or counts."""
    manifest = files.verify(root)
    cfg = files.read_json(root / "config.json")
    if (cfg["study"] != "vigil.social.v2" or cfg.get("strategy") != {"guide": "explore"}
            or cfg["channels"] != "personal" or cfg["silent"] or not cfg["convene"] or not cfg["renew"]
            or cfg["memory"] != "evidence" or "routes" in cfg or "conduct" in cfg
            or not 2 <= len(cfg["seeds"]) == len(set(cfg["seeds"])) <= 48):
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
    return cfg, games, matches, counts


def fit(root, output):
    cfg, games, matches, counts = training(root)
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
