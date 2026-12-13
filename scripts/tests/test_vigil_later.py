"""A fixed-history attribution cannot move later news into an earlier ballot."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_later as study
from actor_research import perspectives
from actor_vigil import dialogue, social_memory
from test_vigil_cutoff import fixture, seat


def case(words=(), *, jobs=(), memory="evidence"):
    people = [seat(i) for i in range(1, 5)]
    for p in people[:3]:
        book = perspectives.replay_ledger(p["ref"], (1, 2, 3, 4), [], memory)
        if p["ref"] == 1:
            for i, (source, who, channel, intent, target) in enumerate(words, 1):
                book._record(social_memory.Receipt(i, 1, 0., channel, source, target, dialogue.Statement(intent, who)))
                book.events[-1].update(phase="night", revision=i+1)
            for rev, action, ok in jobs:
                p["actions"].append(dict(day=2, phase="day", revision=rev, goal=action, ok=ok))
        p.update(events=list(book.events), estimates=book.estimates, suspect=book.suspect())
    return people, dict(memory=memory, seats=4)


def play(*args, **kwargs):
    players, cfg = case(*args, **kwargs)
    return study.collect(1, "example", players, cfg)


SEEN = (4, 4, "sight_change", "sight_change", 0)
TRUE = (2, 4, "talk", "change", 3)
FALSE = (2, 3, "aside", "report", 1)


def test_initial_suspicion_is_not_a_real_vote_and_same_frame_is_not_a_later_job():
    row = play([TRUE], memory="recent", jobs=[(2, "shelter", True), (3, "rescue", False), (4, "vote", True)])
    scored = study.summarize([row])
    assert row["overheard"] == row["words_match"] == row["next_ballot"] == 1
    assert not row["sights_match"] and not row["aside"]
    assert scored["words_credit"] > 0 and scored["sights_credit"] == pytest.approx(0)
    w = scored["words"]
    assert w["from_none"] == w["correct"] == w["same_revision"] == w["rescue"] == 1
    assert not w["shelter"] and not w["none"] and not w["later_success"]


def test_last_moment_sighting_does_not_require_a_later_action():
    row = play([SEEN], jobs=[(2, "return", True)])
    assert row["transform"] == row["sights_match"] == row["sights"]["switch"] == 1
    assert row["sights"]["same_revision"] == row["sights"]["none"] == 1
    assert not row["next_ballot"] and not row["words_match"] and not row["words"]["switch"]
    assert study.summarize([row])["sights_credit"] == pytest.approx(2/9)


def test_both_inclusion_orders_split_credit_and_preserve_an_earlier_wrong_suspicion():
    row = play([FALSE, SEEN], memory="recent", jobs=[(4, "other_job", True)])
    w = row["words"]
    assert row["aside"] == w["switch"] == w["wrong"] == w["again"] == w["other"] == w["later_success"] == 1
    assert row["sights_match"] == 1 and not row["words_match"] and not row["transform"]
    s = study.summarize([row])
    assert s["words_credit"] < 0 < s["sights_credit"]
    assert s["words_credit"] + s["sights_credit"] == pytest.approx((s["at_vote"]-s["at_end"])/s["viewers"])
    assert s["words_credit"] == pytest.approx((s["at_vote"]-s["words_only"])/6)
    assert play([TRUE, SEEN])["sights_match"] == 1


def test_no_future_information_or_jobs_need_to_exist():
    row = play()
    s = study.summarize([row])
    assert s["viewers"] == 3 and s["words_only"] == s["sights_only"] == s["at_vote"] == s["at_end"]
    assert not s["words_credit"] and not s["sights_credit"] and not s["with_later"]


@pytest.mark.parametrize("alter", [
    lambda p: p["events"][0].update(number=2),
    lambda p: p["events"][0].update(suspect_after=3),
    lambda p: p["actions"][0].update(ok=False),
    lambda p: p["actions"][-1].update(revision=0),
    lambda p: p["actions"][-1].update(ok=1),
    lambda p: p.update(evicted=1),
])
def test_missing_ambiguous_and_rewritten_histories_are_rejected(alter):
    players, cfg = case([SEEN], jobs=[(4, "answer", True)])
    alter(players[0])
    with pytest.raises(ValueError):
        study.collect(1, "example", players, cfg)


@pytest.mark.parametrize("edit", [
    dict(aside=1), dict(overheard=1), dict(next_ballot=True), dict(words_only=float("nan")),
    dict(words_only=-1), dict(sights_only=8), dict(sights_only=True), dict(words_match=1),
    dict(sights_match=0), dict(transform=2), dict(speaker="Private name"),
])
def test_released_rows_bound_counts_and_errors_and_do_not_allow_unlisted_fields(edit):
    with pytest.raises(ValueError):
        study.validate({**play([SEEN]), **edit})


@pytest.mark.parametrize("edit", [
    dict(switch=True), dict(switch=2), dict(correct=0), dict(again=2), dict(cleared=1),
    dict(same_revision=-1), dict(later_success=1), dict(returned=1), dict(none=0),
])
def test_source_totals_have_to_partition_the_first_changes(edit):
    r = play([SEEN])
    r["sights"].update(edit)
    with pytest.raises(ValueError):
        study.validate(r)


def test_same_arms_starts_and_terminal_predictions_as_the_parent():
    plan, _, cells, totals = fixture()
    row = study.collect(1, "example", [seat(i) for i in range(1, 5)], dict(seats=4, memory="evidence"))
    blocks = {a: {str(s): deepcopy(row) for s in plan.seeds} for a in plan.arms}
    report = study.calculate("agents", plan, blocks, cells, totals)
    assert report["pooled"]["rooms"] == 4 and report["pooled"]["sights"]["correct"] == 12
    blocks["base"]["9"]["cutoff"]["all_final"] = .1
    with pytest.raises(ValueError):
        study.calculate("agents", plan, blocks, cells, totals)
    blocks["base"].pop("9")
    with pytest.raises(ValueError):
        study.calculate("agents", plan, blocks, cells, totals)
