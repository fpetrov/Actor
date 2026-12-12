from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_prefix as bench


def fixture():
    report = bench.artifacts.read_json(bench.REFERENCE.parent / "local-cpu/report.json")
    rows = []
    cold = {}
    for name, cycle, rotation in bench.order():
        sample = deepcopy(report["cycle" if cycle else "direct"]["runs"][rotation])
        if name == "public":
            sample["response"] = [t / 2 for t in sample["response"]]
            sample["usage"]["cached_input_tokens"] = 71
        rows.append(dict(method=name, cycle=cycle, rotation=rotation, **sample))
        cold.setdefault(name, sample)
    checks = [dict(original="A", public="A", margin=.1, max_delta=.001, tokens=150) for c in bench.cases()]
    for row in checks[-len(bench.counsel.SITUATIONS):]:
        row["repeat"] = "A"
    return dict(cold=cold, checks=checks, rows=rows)


def test_speed_is_insufficient_for_a_different_strategy():
    data = fixture()
    result = bench.summarize(data)
    assert result["candidate"] and result["checked"] == 187 and result["repeated"] == 35
    assert result["bursts"]["direct"]["same"] == 64
    assert result["bursts"]["direct"]["public"]["reused"] == 16 * 71
    data["checks"][18]["public"] = "B"
    result = bench.summarize(data)
    assert result["changed"] == [18] and not result["candidate"]
    data["checks"][18]["public"] = "A"
    data["checks"][-1]["repeat"] = "B"
    assert not bench.summarize(data)["compatible"]
    data["checks"][-1]["repeat"] = "A"
    case = bench.vigil_local.CASES[0]
    options = bench.vigil_local.cue(case).options
    answers = data["rows"][1]["answers"]
    answers[case] = next(v for v in options if v != answers[case])
    assert not bench.summarize(data)["compatible"]


@pytest.mark.parametrize("kind", ["repeat", "turn", "reused", "question", "budget"])
def test_fail_closed_on_incomplete_data(kind):
    data = fixture()
    if kind == "repeat":
        del data["checks"][-1]["repeat"]
    if kind == "turn":
        data["rows"].reverse()
    if kind == "reused":
        data["rows"][0]["usage"]["cached_input_tokens"] = 1
    if kind == "question":
        data["checks"].pop()
    if kind == "budget":
        record = data["rows"][1]["usage"]
        record["input_tokens"] = record["total_tokens"] = 12_700
    with pytest.raises(ValueError):
        bench.summarize(data)


def test_repository_revision_and_prompt_are_bound_even_when_checks_use_the_same_questions():
    q = bench.config("cpu", "x", "y")
    a = bench.config("cpu", "x", "y", bench.smol.REPO)
    b = bench.config("cpu", "x", "y", bench.smol.REPO, "brief")
    assert "repository" not in q and q["revision"] == bench.qwen.REVISION
    assert a["repository"] == bench.smol.REPO and a["revision"] == b["revision"] == bench.smol.REVISION
    assert q["prompts"] == a["prompts"] == b["prompts"]
    assert q["instruction"] == a["instruction"] != b["instruction"]
    with pytest.raises(ValueError):
        bench.config("cpu", "x", "y", "other")
