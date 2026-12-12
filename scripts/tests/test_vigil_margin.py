from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_margin as study


@pytest.mark.parametrize("cycle", [False, True])
@pytest.mark.parametrize("gap", [.25, .25001])
def test_full_repeat_charged_including_every_permutation(monkeypatch, cycle, gap):
    def full(case, style, needs_cycle):
        assert needs_cycle == cycle
        return [0., 1.], 400 if cycle else 200
    monkeypatch.setattr(study.prefix.Reuse, "logits", lambda *args: ([gap, 0.], 200))
    monkeypatch.setattr(study.prefix.Reuse, "cyclic_logits", lambda *args: ([gap, 0.], 400))
    guard = study.Recheck(SimpleNamespace(device="mps", evaluate=full))
    result = guard.answer([study.cognition.Case("choice", "Where?", ("here", "there"), None)],
                          "evidence", cycle=cycle)
    repeat = gap <= .25
    assert result.choices["q00"] == ("B" if repeat else "A")
    assert guard.rechecks == int(repeat)
    assert result.usage["total_tokens"] == 200 * (1+cycle) * (1+repeat)


def test_no_response_changes_needed_to_reject_if_deadlines_are_unchanged():
    record = study.artifacts.read_json(study.design.REFERENCE.parent / "vigil-prefix-mps/rows.json")
    for a, b in zip(record["rows"][::2], record["rows"][1::2], strict=True):
        a["response"] = b["response"] = [.1, .2, .3, .4]
        a["elapsed"] = b["elapsed"] = .5
        a["rechecks"] = b["rechecks"] = 0
    record["checks"] = [dict(original="A", guarded="A", input=150, charged=150, rechecks=0)
                        for _ in study.inputs()]
    for r in record["checks"][-35:]:
        r["repeat"] = "A"
    grade = study.summary(record)
    assert grade["compatible"] and not grade["candidate"] and grade["verified"] == 327
    record["checks"][0]["rechecks"] += 1
    with pytest.raises(ValueError, match="verification pass"):
        study.summary(record)
