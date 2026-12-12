"""Refit an intention policy from unordered, de-identified per-room transition counts."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys

from actor_autonomy import learning
from actor_research import artifacts as files, conversations
from actor_vigil import counsel, social_learning as learn
import vigil_guides


SPEC = "vigil.transitions.v1"
ACTIONS = {k: s.actions for k, s in counsel.SITUATIONS.items()}
DEFAULT_FIT = Path(__file__).resolve().parents[1] / "docs/research/results/vigil-social-fit"


def pack(games):
    """No links to game seed, player, step number, receipt, text, name or coordinates."""
    rooms = []
    for trajectories in games:
        counts = Counter()
        for seq in trajectories:
            for e in seq:
                if (type(e) is not learning.Experience or e.ticks != 1 or e.status == "truncated"
                        or not learn.allowed(e.key, e.legal) or e.next_key and not learn.allowed(e.next_key, e.next_legal)
                        or not (e.progress * 20).is_integer() or e.outcome not in (None, -1., 1.)):
                    raise ValueError("Cannot encode this transition")
                counts[e.key, e.action, e.next_key, int(20 * e.progress), int(e.outcome or 0)] += 1
        rooms.append([list(k) + [n] for k, n in sorted(counts.items())])
    return sorted(rooms)


def unpack(rooms, seats):
    """One unordered bag per independent game. No grouping by player."""
    if (type(seats) is not int or not 2 <= seats <= 8 or type(rooms) is not list
            or not 2 <= len(rooms) <= 48):
        raise ValueError("Invalid room counts")
    games = []
    for bag in rooms:
        if type(bag) is not list or len(bag) > 64 * seats:
            raise ValueError("Expected a bounded bag of transitions")
        samples, outgoing, incoming, terminals = [], Counter(), Counter(), 0
        for row in bag:
            if type(row) is not list or len(row) != 6:
                raise ValueError("Invalid transition record")
            k, action, nxt, points, end, n = row
            if (not all(type(v) is str for v in (k, action, nxt)) or k not in ACTIONS
                    or action not in ACTIONS[k] or nxt and nxt not in ACTIONS
                    or not all(type(v) is int for v in (points, end, n))
                    or not 1 <= n <= 64 * seats - len(samples) or end not in (-1, 0, 1)
                    or bool(nxt) == bool(end)):
                raise ValueError("Unknown or invalid edge")
            if k.startswith("vote_"):
                valid = points in (-5, 0, 5)
            else:
                valid = points == 0 or points == -1 and action != "silence"
            if not valid:
                raise ValueError("Unknown credit")
            e = learning.Experience(k, ACTIONS[k], action, 1, points / 20, nxt, ACTIONS.get(nxt, ()),
                                    "continue" if nxt else "terminated", float(end) if end else None)
            samples.extend([e] * n)
            outgoing[k] += n
            if nxt:
                incoming[nxt] += n
            else:
                terminals += n
        if (incoming - outgoing or terminals > seats or len(samples) > 64 * terminals
                or samples and not terminals):
            raise ValueError("Inconsistent terminal or successor counts")
        reached = {""}
        for _ in range(len(outgoing)):
            reached.update(e.key for e in samples if e.next_key in reached)
        if set(outgoing) - reached:
            raise ValueError("Closed cycle without a terminal path")
        # Keep room membership for the support threshold and leave-one-room-out checks.
        games.append([samples])
    if pack(games) != rooms:
        raise ValueError("Noncanonical or duplicate rows")
    return games


def choices(model):
    return {k: model.choose(k, mask) for k, mask in ACTIONS.items()}


def compare(model, ref):
    """The frequency sort can change the last bits of floating point sums."""
    def without_values(state):
        d = state["model"]
        return dict(state, model=dict(d, rows=[r[:3] for r in d["rows"]]))

    a, b = model.export(), ref.export()
    if without_values(a) != without_values(b) or choices(model) != choices(ref):
        raise ValueError("Different estimates, support, update counts or choices")
    errors = [abs(x[-1] - y[-1]) for x, y in zip(a["model"]["rows"], b["model"]["rows"], strict=True)]
    if max(errors, default=0) > 1e-12:
        raise ValueError("Different Q values")
    return max(errors, default=0.)


def stress(games, model):
    base = choices(model)
    folds = [choices(learn.Returns().fit(games[:i] + games[i+1:])) for i in range(len(games))]
    totals = Counter(e.key for room in games for batch in room for e in batch)
    by_situation = {}
    for key, action in base.items():
        same = sum(fold[key] == action for fold in folds)
        by_situation[key] = dict(examples=totals[key], action=action, same=same,
                                 fallback=sum(fold[key] is None for fold in folds),
                                 changed_to_action=sum(f[key] is not None and f[key] != action for f in folds))
    stable = [k for k, a in base.items() if a and by_situation[k]["same"] == len(folds)]
    alternatives = {}
    supported = [s for game in games for rows in game for s in rows if model.rooms[s.key, s.action] >= 2]
    for name, credit, passes in [
        ("result_only", replace(learn.CREDIT, progress_weight=0.), 10),
        ("feedback_only", replace(learn.CREDIT, outcome_weight=0.), 10),
        ("discount", replace(learn.CREDIT, gamma=.8), 10),
        ("short", learn.CREDIT, 3),
        ("extended", learn.CREDIT, 30),
    ]:
        candidate = learn.Returns()
        candidate.model = learning.Values(credit, min_support=2).fit(supported, passes=passes)
        policy = choices(candidate)
        changed = sorted(k for k in base if base[k] != policy[k])
        alternatives[name] = dict(changed=changed, affected=sum(totals[k] for k in changed),
                                  choices=sum(a is not None for a in policy.values()))
    return dict(folds=len(folds), by_situation=by_situation, stable=stable, stable_examples=sum(totals[k] for k in stable),
                alternatives=alternatives)


def reference(fit):
    meta = files.verify(fit)
    original = files.read_json(fit / "config.json")
    if original["study"] != "vigil.fit.social.v1" or "values.json" not in meta["files_sha256"]:
        raise ValueError("Expected an earlier verified social policy")
    cfg = dict(study=SPEC, fit=meta["config_sha256"], weights=meta["files_sha256"]["values.json"],
               expected_games=len(original["seeds"]), seats=original["seats"], source=original["input_manifest"])
    return cfg, learn.Returns.restore(files.read_json(fit / "values.json"))


def save(fit, cfg, rooms, output):
    expected, baseline = reference(fit)
    if cfg != expected or len(rooms) != cfg["expected_games"]:
        raise ValueError("Different training set")
    games = unpack(rooms, cfg["seats"])
    totals = Counter(e.key for game in games for batch in game for e in batch)
    report = files.read_json(fit / "report.json")
    if totals.total() != report["decisions"] or dict(totals) != report["opportunities"]:
        raise ValueError("Opportunity counts differ from original fit")
    model = learn.Returns().fit(games)
    error = compare(model, baseline)
    changes = stress(games, model)
    run = files.Run(output, cfg)
    files.save(output / "edges.json", rooms)
    files.save(output / "values.json", model.export())
    run.finish(dict(config_sha256=run.config, decisions=totals.total(), max_abs_error=error,
                    equivalent_choices=len(ACTIONS), chosen=sum(a is not None for a in choices(model).values()),
                    **changes), [sys.modules[__name__], vigil_guides, learn, learning, counsel, conversations, files])
    files.verify(output)


def collect(root, fit, output):
    cfg, baseline = reference(fit)
    if files.checksum(root / "manifest.json") != cfg["source"]:
        raise ValueError("Different original training set")
    _, games, _, _ = vigil_guides.training(root)
    if learn.Returns().fit(games).export() != baseline.export():
        raise ValueError("Original training no longer matches")
    save(fit, cfg, pack(games), output)


def replay(path, fit, output):
    if "edges.json" not in files.verify(path)["files_sha256"]:
        raise ValueError("Missing verified transition counts")
    save(fit, files.read_json(path / "config.json"), files.read_json(path / "edges.json"), output)
    files.match(path, output, include=("edges.json", "values.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--train", type=Path, help="private exploration recordings from the matching run")
    inputs.add_argument("--replay", type=Path, help="public archive containing only transition counts")
    parser.add_argument("--fit", type=Path, default=DEFAULT_FIT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.train:
        collect(args.train, args.fit, args.output)
    else:
        replay(args.replay, args.fit, args.output)
