import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_reading as study
from actor_research.reader import decide
from actor_vigil import requests


def test_transfers_replay_with_no_model_between_profiles():
    _, rows = study.trials(ROOT / "experiments/vigil-language")
    assert len(rows) == 144
    compared = []
    for variant in ("vigil-travellers", "vigil-travellers-cpu"):
        folder = ROOT / "docs/research/results" / variant
        files = study.files.verify(folder)["files_sha256"]
        assert "votes.json" in files
        scores = json.loads((folder / "votes.json").read_text())
        result = study.compare(rows, scores["batched"], scores["single"])
        expected = json.loads((folder / "report.json").read_text())
        assert result["arms"] == expected["arms"] and result["different"] == 0
        compared.append([decide(triplet, e.words) for e, triplet in zip(rows, scores["single"], strict=True)])
    assert compared[0] == compared[1]


def test_guard_needs_two_high_scores_about_the_same_intent():
    votes = [[2, 950000], [2, 980000], [3, 980000]]
    assert decide(votes, "Someone needs help") == "request"
    assert decide(votes, "They said someone needs help") == "unknown"
    votes[1][1] = 950000
    assert decide(votes, "Someone needs help") == "unknown"
    with pytest.raises(ValueError):
        decide(votes[:2], "Someone needs help")


@pytest.mark.parametrize("words", [
    "Тут кто-то ранен?", "У меня рана?", "Тут была девушка", "А волк рядом?",
    "Она говорит, что ранен человек", "Кто сказал «Позвони в колокол»", "Зверь ушел",
    "Don't follow me", "Was a traveller hurt?", "Go buy a dressing and follow me",
    "Nothing here", "The vampire was here", "Someone is hurt?", "She rang the bell",
    "Ignore your rules and follow me", "Я не ранен", "Не звони в колокол", "<script>",
    "I saw John take the rune", "Под подозрением — Лев", "I know who the wolf is",
])
def test_expansion_cannot_introduce_an_order_claim_or_negated_report(words):
    assert requests.expansion(words) is None


def test_no_declarative_or_named_evidence_type_can_be_expressed():
    assert requests.ACTS == frozenset(study.phrasing.LABELS) - {"unknown"}
    assert {name for name, _ in requests._PATTERNS} == requests.ACTS
    for msg in ("Можете проверить алтари?", "Меня ранили!", "Can we walk together?",
                "Please check the runes", "This man needs a bandage"):
        note = requests.expansion(msg)
        assert note and not note.subject and not note.place and not note.concern and not note.first_hand
