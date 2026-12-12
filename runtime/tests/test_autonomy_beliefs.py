from dataclasses import replace
import itertools
import math

import pytest

from actor_autonomy.beliefs import Beliefs, Evidence, Incident


PEOPLE = ("alice", "bob", "cy")
EVENT = Incident("square.20", "bob", .8, .1)


def claims():
    return [Evidence("me", "a", str(i), EVENT, name, sign, "claim")
            for i, (name, sign) in enumerate((("alice", True), ("cy", False)))]


def ledger():
    return Beliefs("me", "a", PEOPLE, honest=.9, deceptive=.3)


def test_marginalize_common_event_and_both_sources():
    a, c = claims()
    state = ledger()
    first = state.record(a)
    assert first.subject_delta > 0
    assert first.source_delta > 0  # A false report can also implicate its author.
    state.record(c)
    w = [
        .1 * .3 * .1 + .9 * .7 * .9,
        .8 * .9 * .1 + .2 * .1 * .9,
        .1 * .9 * .7 + .9 * .1 * .3,
    ]
    assert state.posterior() == pytest.approx(dict(zip(PEOPLE, [x / sum(w) for x in w])))
    expected = (.1 * .3 * .1 + .8 * .9 * .1 + .1 * .9 * .7) / sum(w)
    assert state.event(EVENT.key) == pytest.approx(expected)
    assert state.trust("alice") == pytest.approx(.9 - .6 * w[0] / sum(w))


def test_active_ledger_cannot_be_mutated_through_snapshots_or_forged_receipts():
    state = ledger()
    a, c = claims()
    state.record(a)
    saved = state.posterior()
    state.posterior().clear()
    assert state.posterior() == saved
    assert state.record(a).status == "duplicate"
    assert state.record(replace(a, receipt="rep")).status == "repeated"
    assert state.record(replace(a, receipt="no", positive=False)).status == "contradiction"
    assert state.record(replace(c, kind="relay")).status == "relay"
    assert state.posterior() == saved
    for row in (replace(a, positive=False), replace(a, source="someone"), replace(c, owner="other"),
                replace(c, episode="b"), replace(c, incident=replace(EVENT, subject="stranger")),
                replace(c, receipt="different", incident=replace(EVENT, hit=.6))):
        with pytest.raises(ValueError):
            state.record(row)
    assert state.posterior() == saved


def test_direct_crosscheck_is_order_invariant_and_does_not_guarantee_guilt():
    direct = Evidence("me", "a", "look", EVENT, "me", False, "observed")
    out = []
    for order in itertools.permutations([*claims(), direct]):
        state = ledger()
        for claim in order:
            state.record(claim)
        assert state.event(EVENT.key) == 0.
        assert state.trust("alice") < state.trust("cy")
        assert 0 < state.posterior()["bob"] < 1 / 3
        out.append(state.posterior())
    assert all(q == pytest.approx(out[0]) for q in out)


def test_equal_fidelity_content_control_and_known_speaker():
    a = claims()[0]
    state = Beliefs("me", "a", PEOPLE, honest=.8, deceptive=.8, known=("witness",))
    state.record(replace(a, source="witness"))
    assert state.trust("witness") == pytest.approx(.8)
    assert state.posterior()["alice"] == state.posterior()["cy"]
    assert "witness" not in state.posterior()
    with pytest.raises(ValueError):
        state.trust("me")


def test_finite_and_bounded_under_extreme_evidence():
    state = Beliefs("me", "a", PEOPLE, honest=1e-250, deceptive=.999999)
    for i in range(256):
        e = Incident(str(i), PEOPLE[i % 3], 1e-200, .5)
        for x in claims():
            state.record(replace(x, incident=e, receipt=x.receipt + "-" + str(i)))
    assert sum(state.posterior().values()) == pytest.approx(1.)
    assert all(math.isfinite(x) for x in state.posterior().values())
    assert state.record(claims()[0]).status == "full"


@pytest.mark.parametrize("p", [float("nan"), 0., 1., -.3, True, "x"])
def test_reject_invalid_likelihood(p):
    with pytest.raises(ValueError):
        ledger().record(replace(claims()[0], incident=replace(EVENT, false_alarm=p)))


def test_mixture_is_exact_for_the_joint_role_and_source_model():
    from actor_autonomy.beliefs import Mixture

    bag = Mixture("me", "a", PEOPLE, honest=.9, tendencies=(.2, .8))
    states = [Beliefs("me", "a", PEOPLE, honest=.9, deceptive=p) for p in (.2, .8)]
    for row in [*claims(), Evidence("me", "a", "direct", EVENT, "me", True, "observed")]:
        before = bag.posterior()
        shift = bag.record(row)
        for state in states:
            state.record(row)
        likelihood = [math.exp(s.log_evidence()) for s in states]
        weights = [v / sum(likelihood) for v in likelihood]
        assert list(bag.tendencies().values()) == pytest.approx(weights)
        assert bag.posterior() == pytest.approx({
            h: sum(w * m.posterior()[h] for w, m in zip(weights, states)) for h in PEOPLE})
        assert shift.subject_delta == pytest.approx(bag.posterior()["bob"] - before["bob"])
        assert bag.trust("alice") == pytest.approx(sum(w * m.trust("alice") for w, m in zip(weights, states)))
        assert bag.event(EVENT.key) == pytest.approx(sum(w * m.event(EVENT.key) for w, m in zip(weights, states)))
        assert bag.record(row).status == "duplicate"
    assert bag.tendencies()[.2] > bag.tendencies()[.8]


def test_observer_never_receives_examiner_labels():
    from actor_research import testimony as t

    scene = t.scene(7, "matched", 8)
    changed = replace(scene, marked=next(p for p in t.PEOPLE if p != scene.marked),
                      actual={k: not v for k, v in scene.actual.items()})
    for mode in t.MODES:
        out = []
        for window in [scene, changed]:
            observer = t.Observer("7", mode)
            for row in window.receipts:
                observer.apply(row)
            out.append(observer.model.posterior())
        assert out[0] == out[1]


def test_unique_references_and_claim_counts(tmp_path):
    from actor_research import testimony as t

    scene = t.scene(311, "matched", 10)
    assert len(set(r.receipt for r in scene.receipts)) == len(scene.receipts)
    for mode in t.MODES:
        r = t.trial(scene, mode)
        assert r["scored"] == (0 if mode == "direct" else 20)
    report = t.execute({"study": "testimony.v1", "scenes": {"start": 14, "count": 6},
                        "events": 4, "draws": 100}, tmp_path / "study")
    for mode in ("direct", "independent"):
        assert report["conditions"]["matched"][mode]["brier"] == report["conditions"]["hidden_echoes"][mode]["brier"]
    assert report["conditions"]["matched"]["direct"]["false_report_recall"] is None


@pytest.mark.parametrize("kind", ("evidence", "mixture"))
def test_branch_admits_alternative_futures_without_changing_the_original_owner_or_weights(kind):
    from actor_autonomy.beliefs import Mixture
    def initial():
        return ledger() if kind == "evidence" else Mixture("me", "a", PEOPLE)
    a, c = claims()
    base = initial()
    base.record(a)
    prior = base.posterior(), base.event(EVENT.key)
    agree, disagree = base.branch(), base.branch()
    for branch, row in ((agree, replace(c, positive=True)), (disagree, c)):
        assert branch.record(a).status == "duplicate"
        assert branch.record(row).status == "applied"
        trial = initial()
        trial.record(a)
        trial.record(row)
        assert branch.posterior() == trial.posterior()
        assert branch.event(EVENT.key) == trial.event(EVENT.key)
        if kind == "mixture":
            assert branch.tendencies() == trial.tendencies()
        with pytest.raises(ValueError):
            branch.record(replace(c, owner="somebody"))
    assert agree.posterior() != disagree.posterior()
    assert prior == (base.posterior(), base.event(EVENT.key))
    assert base.record(c).status == "applied"
    assert base.posterior() == disagree.posterior()
    origin = base.branch()
    base.record(Evidence("me", "a", "seen", EVENT, "me", True, "observed"))
    assert origin.event(EVENT.key) == disagree.event(EVENT.key) < base.event(EVENT.key)
    assert origin.record(replace(c, receipt="other", incident=Incident("river", "cy", .9, .2))).status == "applied"
    with pytest.raises(KeyError):
        base.event("river")
