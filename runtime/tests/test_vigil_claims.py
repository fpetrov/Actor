import pytest

from actor_vigil import claims


def heard(i, who=2, subject=3, act="report", **more):
    return dict(dict(number=i, source=who, subject=subject, voice="council", target=0, intent=act, day=1),
                **more)


def view(receipts, **kwargs):
    return claims.project(1, (1, 2, 3, 4), 1, receipts, **kwargs)


def found(result, player):
    row = result.rows[result.candidates.index(player)]
    return {k for k, v in zip(claims.COLUMNS, row, strict=True) if v}


def test_private_inputs_and_order_never_create_support():
    receipts = [heard(1, who=1), heard(2, who=2, subject=0, act="ask")]
    assert not any(any(row) for row in view(receipts).rows)
    receipts.append(heard(3, speaker_role="vampire", trust_before=.1, role="villager", truth=2))
    a = view(receipts)
    assert found(a, 2) == {"testified", "opened", "rune_witness"}
    assert found(a, 3) == {"identified", "first_target", "rune_claim"}
    assert not found(a, 4)
    assert a == view([heard(1)]) == view([heard(1), heard(2)])
    # Reassign every label, reverse the list, keep the same physical events.
    b = claims.project(32, (41, 14, 32, 28), 1, [heard(1, 41, 28)])
    for before, after in ((2, 41), (3, 28), (4, 14)):
        assert found(a, before) == found(b, after)


def test_story_ablation_keeps_recipient_and_authorship():
    receipts = [heard(1, 6, 3, "recognize"), heard(2, 2, 3, "mirror"),
                heard(3, 2, 4), heard(4, 4, 1), heard(5, 4, 1, "alibi")]
    a, b = view(receipts), view(receipts, neutral=True)
    assert {"named_me", "conflict"} <= found(a, 4)
    assert {"other_claim", "multiple", "resident"} <= found(a, 3)
    assert "rune_claim" in found(b, 3) and "other_claim" not in found(b, 3)
    assert "conflict" in found(a, 2)
    plain = tuple(c for c in claims.COLUMNS if c not in claims.FEATURES["story"])
    assert a.project(plain) == b.project(plain)


def test_echo_is_not_a_second_witness_and_a_sight_overrides_any_model():
    one = [heard(1), heard(2, 4, 3, "relay")]
    assert "endorsed" in found(view(one), 3) and "multiple" not in found(view(one), 3)
    assert view(one) == view(one + [heard(3, 4, 3, "accuse")])
    for mode in claims.CERTAIN:
        assert view(one + [heard(3, voice=mode)]) is None


@pytest.mark.parametrize("received", [
    [heard(1, voice="aside", target=4)],
    [heard(1), heard(1)], [heard(1, day=2)], [heard(1, voice="system")],
    [heard(1, who=0)], [heard(1, who=66)], [heard(1, day=True)],
])
def test_unauthorized_or_invalid_events_rejected(received):
    with pytest.raises(ValueError):
        view(received)


def test_prediction_abstains_on_ties_and_incomplete_support():
    assert claims.decide((7, 8), (.5, .5), .4) == 0
    assert claims.decide((7, 8), (.37, .63), .64) == 0
    assert claims.decide((7, 8), (.36, .64), .64) == 8
    with pytest.raises(ValueError):
        claims.decide((7, 8), (.36, .65), .64)
