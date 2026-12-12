from argparse import Namespace
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_reword as study


def test_regrade_rephrasing_without_local_weights(tmp_path):
    folder = ROOT / "docs/research/results"
    inputs = folder / "vigil-reword"
    out = tmp_path / "details"
    labels = ROOT / "experiments/vigil-language/review.json"
    study.score(Namespace(source=inputs, labels=labels, output=out))
    assert study.files.read_json(out / "report.json") == study.files.read_json(
        folder / "vigil-reword-score/report.json")
    lines = study.files.read_json(inputs / "lines.json")
    assert len(lines) == 72
    review = study.files.read_json(labels)
    review["lines_sha256"] = "wrong"
    changed = tmp_path / "reviews.json"
    study.files.save(changed, review)
    with pytest.raises(ValueError):
        study.score(Namespace(source=inputs, labels=changed, output=tmp_path / "wrong"))


def test_no_recipient_or_attempt_to_decode_partial_answers():
    left = study.prompts({"report": 50, "defend": 2, "mirror": 1, "invite_kit": 4})
    assert left == study.prompts({"invite_kit": 2})
    assert len(left) == 4
    assert study.decode("hello", False) == ""
    assert study.decode("<think>anything", True) == ""
    assert study.decode("hello\nnow", True) == ""
    assert study.decode("А" * 81, True) == ""
    assert study.decode(" «Позови кого-нибудь» ", True) == "Позови кого-нибудь"


def test_separate_wrong_intent_and_alerts():
    report = study.metrics(["summon", "follow_up", "stay", "deny"],
                           ["request", "unknown", "challenge", "alarm"])
    assert report == dict(n=4, asked=3, recognised=1, missed=1, confusion=1, false=1, false_alarm=1)
    with pytest.raises(ValueError):
        study.assess(["summon"], [], [])
