"""Check whether short surface forms can explain raw continuation accuracy offline."""
from collections import Counter, defaultdict
import json
from pathlib import Path

import vigil_continuations as study
from actor_research import artifacts, stats


def shortest(lengths, target):
    indices = [i for i, n in enumerate(lengths) if n == min(lengths)]
    return indices, int(target in indices) / len(indices)


def score(tasks, rows):
    results = defaultdict(Counter)
    for c, row in zip(tasks, rows, strict=True):
        if c.group not in study.HINTS or c.target is None:
            continue
        raw, neutral = (row[key]["scores"] for key in ("conditional", "neutral"))

        def choose(values):
            return min(range(len(c.options)), key=lambda i: (-values[i], c.options[i]))

        a, b = choose(raw), choose(neutral)
        group = results[c.group]
        fewest, credit = shortest(row["lengths"], c.target)
        group.update(items=1, correct=a == c.target, without_question=b == c.target,
                     same=a == b, chose_shortest=a in fewest, shortest_expected=credit)
        if c.group == "likelihood":
            least = min(range(len(c.options)), key=lambda i: int(c.options[i]))
            group.update(least_correct=least == c.target, chose_least=a == least)
    return stats.rounded(dict(results))


def audit(root):
    archive = artifacts.verify(root)
    cfg = artifacts.read_json(root / "config.json")
    rows = artifacts.read_json(root / "rows.json", 4_000_000)
    if ("rows.json" not in archive["files_sha256"] or cfg != study.protocol(cfg["torch"], cfg["transformers"])
            or set(rows) != set(study.MODELS)):
        raise ValueError("Wrong scoring protocol")
    models = {k: study.measure_results(v) for k, v in rows.items()}
    if stats.rounded(models) != artifacts.read_json(root / "report.json")["models"]:
        raise ValueError("Unreproducible scores")
    return {k: score(study.cases(), v) for k, v in rows.items()}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "docs/research/results/vigil-continuations"
    print(json.dumps(audit(root), indent=2))
