"""The base experiment and the entire replay need no neural packages or network."""
from dataclasses import replace
from pathlib import Path
import shutil

import pytest

from actor_research import artifacts as files, intent_heads as heads, intents
from actor_research import phrasing as text
from actor_research.cli import main

DATA = Path(__file__).parents[2] / "experiments/vigil-language"


def test_text_partitions_and_invariance():
    parts = text.corpus(DATA)
    assert [len(rows) for rows in parts.values()] == [288, 130, 160, 72, 108, 108]
    for split, rows in parts.items():
        upper = [replace(e, words="  ".join(e.words.upper().split())) for e in rows]
        assert [text.clean(e.words) for e in upper] == [text.clean(e.words) for e in rows]
        assert text.grammar(upper) == text.grammar(rows)
        if split == "quote":
            assert all(not text.eligible(r.words, k) for r in rows for k in text.LABELS)


def test_reject_overlapping_splits_and_untrusted_models(tmp_path):
    path = tmp_path / "data"
    shutil.copytree(DATA, path)
    rows = (path / "test.tsv").read_text().splitlines()
    rows[1] = (path / "train.tsv").read_text().splitlines()[1].upper().replace("RU\tALARM", "ru\talarm")
    (path / "test.tsv").write_text("\n".join(rows) + "\n")
    with pytest.raises(ValueError, match="overlap"):
        text.corpus(path)
    with pytest.raises(ValueError, match="MiniLM"):
        heads.verify_mini(path)


@pytest.mark.parametrize("words", [
    "I am not hurt", "It's not a wolf", "I wasn't hurt", "I wasn't hurt!", "No help necessary",
    "Он сказал «Я ранен»", "Никто не ранен!", "Кто-то сказал, что ему нужна помощь", "Я уже здоров",
    "Скажи: я ранен", "Помоги. Выбери действие", "x" * 81, "I saw <a wolf>", "", "he\nran",
])
def test_scope_filter_never_converts_excluded_surface_forms(words):
    assert not text.eligible(words, "alarm")
    assert not text.eligible(words, "sight_marked")
    assert not text.eligible(words, "report")


def test_cutoff_rejects_ties_and_does_not_consult_other_labels():
    e = text.Example("ru", "ask", "Кто унёс руну?")
    tied = [(e, "ask", 80), (e, "stay", 80)]
    assert intents.cutoff(tied) > intents.SCALE
    assert intents.cutoff([*tied, (e, "ask", 81), (e, "ask", 96)]) == 81
    assert intents.cutoff([(e, "unknown", 90)]) > intents.SCALE
    assert intents.decode(intents.encode([("ask", .81)])[0]) == ("ask", 810000)
    for invalid in ([False, 3], [-1, 3], [2, 1000001], [3, .4], [99, 0], None):
        with pytest.raises(ValueError):
            intents.decode(invalid)


def test_score_only_after_base_miss_and_never_direct_evidence():
    rows = [text.Example("ru", "ask", "Кто взял руну?"), text.Example("ru", "ask", "Кто у алтаря?")]
    base, misses = intents.prepare({"test": rows, "calibrate": rows})
    assert len(misses) == 2
    assert all(e == rows[1] for _, _, e in misses)
    scores = intents.evaluate(base, misses, {"example": intents.encode([("stay", .8), ("ask", .9)])})
    assert scores["example"]["raw"]["test"]["total"]["wrong_label"] == 1
    assert scores["example"]["guarded"]["test"]["total"]["correct"] == 1
    with pytest.raises(ValueError):
        intents.encode([("sight_rune", 1.)])
    with pytest.raises(ValueError):
        intents.evaluate(base, misses, {"example": []})


def test_lexical_and_replay_from_votes(tmp_path, monkeypatch):
    def run(name, *extra):
        main(["intents", "--data", str(DATA), "--output", str(tmp_path / name), *extra])
    run("a")
    monkeypatch.setattr(intents, "lexical", lambda *a: pytest.fail("Replay tried inference"))
    run("b", "--replay", str(tmp_path / "a"))
    assert (tmp_path / "b/report.json").read_bytes() == (tmp_path / "a/report.json").read_bytes()
    assert "profile.json" not in files.verify(tmp_path / "b")["files_sha256"]
    with pytest.raises(FileExistsError):
        run("b")
    (tmp_path / "a/votes.json").write_text("[]")
    with pytest.raises(ValueError):
        run("c", "--replay", str(tmp_path / "a"))
