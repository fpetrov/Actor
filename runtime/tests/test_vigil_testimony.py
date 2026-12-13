"""A witness adviser must leave the ordinary evidence model intact."""
import itertools
import json

import pytest

from actor_autonomy.conditional import Model, Observation
from actor_vigil import social, strategy, testimony
from test_vigil_social import said, scene, update


def example(*, n=6, coefficient=3):
    rows = tuple(tuple(map(int, bits)) for bits in ("000000000", "011000100", "111000000"))
    model = Model(testimony.COLUMNS, (0, 0, 0, 0, 0, 0, coefficient, 0, 0))
    return testimony.packet(model, [Observation(rows, 1, n)])


def profile(**kw):
    return strategy.build(mode="rules", witness=example(**kw), sources={"witness": "f" * 64})


def meeting(order=(2, 3, 4), *, extra=(), **kwargs):
    source, named, accuser = order
    lines = [(source, "report", named), (accuser, "accuse", source), (accuser, "accuse", named),
             (source, "deny", 0), (named, "deny", 0)]
    return scene(*extra, *(said(*line, mode="council") for line in lines), phase="voting", **kwargs)


@pytest.mark.parametrize("order", itertools.permutations((2, 3, 4)))
def test_witness_matches_features_independent_of_person_and_ballot_seat(order):
    v = meeting(order)
    base = social.Perspective()
    before = update(base, v)
    first = profile().open()
    after = update(first, v)
    assert before.facts["vote_ref"] == base.book.suspect() == first.book.suspect() == 0
    assert first.book.estimates == base.book.estimates and first.book.events == base.book.events
    assert after.facts["vote_ref"] == order[0] and after.facts["vote_index"] == order[0] + 3
    assert first.select.recent == {1: testimony.Advice("supported", order[0], order[0])}
    assert first.strategy_sources == {"witness_considered": 1, "witness_suggested": 1}
    assert not first.select(None, None)
    other = profile().open()
    assert not other.strategy_sources and not other.select.recent


def test_observation_only_makes_the_same_suggestion_without_changing_a_vote():
    observer = profile().witness_selector(apply=False)
    p = social.Perspective(select=observer)
    assert update(p, meeting()).facts["vote_index"] == 0
    assert observer.recent == {1: testimony.Advice("supported", 2, 2)}
    for rev in range(2, 70):
        assert update(p, meeting(seq=rev)).facts["vote_ref"] == 0
    assert len(observer.recent) == 64 and observer.sources["witness_suggested"] == 1


@pytest.mark.parametrize("options,reason", [({"n": 4}, "rare"), ({"coefficient": 0}, "disagree")])
def test_both_agreement_and_frequency_are_required(options, reason):
    p = profile(**options).open()
    assert update(p, meeting()).facts["vote_index"] == 0
    assert p.select.recent[1].status == reason and not p.select.recent[1].agreed
    assert p.strategy_sources == {"witness_considered": 1}


@pytest.mark.parametrize("kwargs", [
    {"offset": 4}, {"day": 2}, {"role": "vampire"}, {"role": "werewolf"},
    {"extra": [said(3, "", mode="sight_rune")]}, {"extra": [said(3, "", mode="sight_clear")]},
    {"extra": [said(2, "report", 1, mode="council")]},
])
def test_gaps_other_days_direct_sight_and_locked_votes_bypass_the_selector(kwargs):
    v = meeting(**kwargs)
    p = profile().open()
    assert update(p, v).facts["vote_ref"] == update(social.Perspective(), v).facts["vote_ref"]
    assert not p.select.recent


def test_missing_seat_and_existing_nominations_are_binding():
    p = profile().open()
    v = meeting()
    del v.council.seats[-1]
    assert not update(p, v).facts["vote_ref"] and not p.select.recent
    assert p.select.vote(p.book, {2: 5, 3: 6, 4: 7}, 3, 2) == 3 and not p.select.recent
    for additions in ({1: 4}, {5: 8}):
        # A non-travelling resident can also have a seat. Never return one as a candidate.
        assert p.select.vote(p.book, {2: 5, 3: 6, 4: 7, **additions}, 0, 3) == (0 if 1 in additions else 2)


@pytest.mark.parametrize("bad", [
    lambda d: d["examples"].extend(d["examples"]),
    lambda d: d["examples"][0].__setitem__(1, True),
    lambda d: d["examples"][0].__setitem__(2, 0),
    lambda d: d["examples"][0][0].reverse(),
    lambda d: d["examples"][0][0].pop(),
    lambda d: d["model"]["columns"].reverse(),
    lambda d: d["model"]["weights"].__setitem__(0, float("inf")),
    lambda d: d.update(names=["private"]),
])
def test_no_malformed_rows_ambiguous_encoding_or_fields_in_profile(bad):
    data = example()
    bad(data)
    with pytest.raises(ValueError):
        testimony.restore(data)


def test_strategy_format_is_explicit_and_rejects_another_ballot_policy():
    raw = json.loads(profile().encode())["settings"]
    assert raw["spec"] == strategy.WITNESS_SPEC
    for key, value in (("memory", "recent"), ("mode", "ensemble"), ("sources", {}),
                       ("spec", strategy.SPEC), ("witness", None)):
        updated = {**raw, key: value}
        with pytest.raises(ValueError):
            strategy.Profile(strategy.fingerprint(updated), strategy.canonical(updated))
    with pytest.raises(ValueError):
        strategy.build(mode="rules").witness_selector()


def test_only_decode_bounded_complete_wire_bytes():
    original = profile()
    blob = original.encode()
    assert strategy.decode(blob) == original
    for bad in (blob.decode(), blob + b" " * strategy.MAX_BYTES, blob[:-5], blob.replace(b'011000100', b'011000101'),
                blob.replace(b'"witness":', b'"witness":1,"witness":'), b'\xff', b"[" * 9000):
        with pytest.raises(ValueError):
            strategy.decode(bad)
