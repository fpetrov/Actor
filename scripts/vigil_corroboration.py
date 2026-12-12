"""Compare supplements to an abstention on verified per-observer testimony."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_autonomy import conditional
from actor_research import artifacts as files, stats, witnesses
from actor_vigil import claims, corroboration as policy
import vigil_audit
import vigil_claims
import vigil_debrief
import vigil_matrix


PLAN = vigil_claims.PLANS / "corroboration.json"
DATA = PLAN.parents[2] / "docs/research/results"
OUTCOMES = ("correct", "mistaken", "abstained")


def design():
    p = files.read_json(PLAN)
    if p["methods"] != list(policy.METHODS):
        raise ValueError("Mismatched supplement methods")
    return p


def trained(fit, plan):
    model = vigil_claims.load(fit)[plan["model"]]
    patterns = witnesses.decode(files.read_json(fit / "patterns.json"))
    observed = (conditional.Observation(claims.subset(b.rows, model.columns), b.label, b.count)
                for b in patterns)
    guard = conditional.Consensus(model.columns, observed, minimum=plan["minimum_observations"])
    return policy.Policies(model, guard, plan["threshold"], plan["high_threshold"])


def key(rows, original, truth):
    """Sort anonymous rows, the evidence mark and the result together."""
    return tuple(sorted("".join(map(str, row)) + str(int(i == original)) + str(int(i == truth))
                        for i, row in enumerate(rows)))


def compress(rooms, threshold):
    counts = Counter()
    for room in rooms:
        for b in room.ballots:
            obs = b.observation
            vote = claims.decide((1, 2, 3), b.evidence, threshold)
            counts[key(claims.subset(obs.rows, policy.COLUMNS), vote - 1 if vote else None, obs.label)] += 1
    return [[list(k), n] for k, n in sorted(counts.items())]


def decode(data):
    if (type(data) is not list or len(data) != 3 or any(type(s) is not str or len(s) != len(policy.COLUMNS) + 2
            or set(s) - {"0", "1"} for s in data) or data != sorted(data)):
        raise ValueError("Invalid anonymous rows")
    marks = [i for i, s in enumerate(data) if s[-2] == "1"]
    truth = [i for i, s in enumerate(data) if s[-1] == "1"]
    if len(truth) != 1 or len(marks) > 1:
        raise ValueError("Inconsistent evidence or terminal result")
    return tuple(tuple(map(int, s[:-2])) for s in data), marks[0] if marks else None, truth[0]


def block(policies, records, parent):
    if type(records) is not list or len(records) > 512:
        raise ValueError("Expected bounded counts")
    methods = {k: Counter(dict.fromkeys(OUTCOMES, 0)) for k in policy.METHODS}
    support, last = Counter(), []
    n = differing = 0
    for data, count in records:
        rows, baseline, truth = decode(data)
        if type(count) is not int or not 1 <= count <= 512 or data <= last:
            raise ValueError("Duplicate or invalid pattern")
        last = data
        n += count
        selected, status = policies.compare(rows, baseline)
        if baseline is None:
            support[status] += count
        differing += (selected["unanimous"] != selected["guarded"]) * count
        for method, vote in selected.items():
            if baseline is not None and method != "automatic" and vote != baseline:
                raise ValueError("Changed an established ballot")
            methods[method]["abstained" if vote is None else "correct" if vote == truth else "mistaken"] += count
    if n != parent["included"]:
        raise ValueError("Missing eligible ballots")
    for k, source in (("evidence", "evidence"), ("automatic", "attributed")):
        reference = parent["models"].get(source, {})
        if any(methods[k][t] != reference.get(t, 0) for t in OUTCOMES):
            raise ValueError("Did not reproduce original shadow choices")
    return dict(included=n, methods=methods, support=support, different=differing)


def combine(blocks):
    methods, support = {k: Counter() for k in policy.METHODS}, Counter()
    for b in blocks.values():
        support.update(b["support"])
        for name in methods:
            methods[name].update(b["methods"][name])
    def values(k, outcome):
        return {int(s): row["methods"][k][outcome] / row["included"] for s, row in blocks.items() if row["included"]}
    comparisons = {}
    for method in policy.METHODS[1:]:
        comparisons[method] = {}
        for outcome in OUTCOMES:
            v = values(method, outcome)
            comparisons[method][outcome] = stats.paired(v, values("evidence", outcome)) if v else None
    return dict(included=sum(b["included"] for b in blocks.values()), methods=methods, support=support,
                different=sum(b["different"] for b in blocks.values()), paired=comparisons)


def config(name, root=DATA):
    p = design()
    if name not in [p["discovery"], *p["evaluation"]]:
        raise ValueError("Unknown follow-up cohort")
    parent = root / ("vigil-claims-" + name)
    fit = root / "vigil-claims-fit"
    inputs = files.read_json(parent / "config.json")
    if (inputs["study"] != vigil_claims.TEST or inputs["panel"] != name
            or inputs["training"] != vigil_claims.reference(fit)
            or inputs["design"]["threshold"] != p["threshold"]
            or inputs["design"]["fit_panel"] != p["training"]):
        raise ValueError("Changed witness cohort or thresholds")
    panel = vigil_claims.registered(inputs)
    return dict(design=p, parent=vigil_claims.reference(parent), panel=name, seeds=panel.seeds)


def save(output, cfg, records):
    name = cfg["panel"]
    if cfg != config(name) or records.keys() != {str(s) for s in cfg["seeds"]}:
        raise ValueError("Different starts or source")
    parent = DATA / ("vigil-claims-" + name)
    if "blocks.json" not in files.verify(parent)["files_sha256"]:
        raise ValueError("Missing witness blocks")
    policies = trained(DATA / "vigil-claims-fit", cfg["design"])
    control = files.read_json(parent / "blocks.json", 8_000_000)["all"]
    result = combine({k: block(policies, r, control[k]) for k, r in records.items()})
    run = files.Run(output, cfg)
    files.save(output / "patterns.json", records)
    run.finish(stats.rounded(dict(config_sha256=run.config, **result)), [sys.modules[__name__], policy, claims,
               conditional, files, stats, witnesses, vigil_audit, vigil_debrief, vigil_matrix, vigil_claims])
    files.verify(output)
    print(name, result["methods"])


def measure(name, private, output):
    cfg = config(name)
    scores = DATA / ("vigil-" + name)
    parent = files.read_json(DATA / ("vigil-claims-" + name) / "config.json")
    registry = files.read_json(DATA.parent / "evidence.json")
    logs = DATA / registry["panels"][name]["logs"]
    panel = vigil_claims.plan(name)
    if (vigil_audit.audited_panel(private, scores, logs, panel) != parent["logs"]
            or vigil_claims.reference(scores) != parent["scores"]):
        raise ValueError("Unexpected witness source")
    _, rooms = vigil_debrief.samples(private, scores, witnesses.collect)
    data = {str(seed): compress((rooms[arm][seed] for arm in panel.arms), cfg["design"]["threshold"])
            for seed in panel.seeds}
    save(output, cfg, data)


def replay(path, output):
    if "patterns.json" not in files.verify(path)["files_sha256"]:
        raise ValueError("Missing anonymous counts")
    save(output, files.read_json(path / "config.json"), files.read_json(path / "patterns.json"))
    files.match(path, output, include=("patterns.json",))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--replay", type=Path)
    source.add_argument("--root", type=Path, help="original private game directory")
    parser.add_argument("--panel", choices=("agents", "coordination", "timing"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.replay:
        if args.panel:
            parser.error("The replay identifies its panel")
        replay(args.replay, args.output)
    else:
        measure(args.panel, args.root, args.output)
