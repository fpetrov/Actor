import pytest

from actor_vigil import inquiry, pb, social
from actor_vigil.supplies import deal
from test_vigil_social import participant, said, scene, update


def make(*rows, coins=3, stage=0, completed=0, items=(), **kwargs):
    v = scene(*rows, inventory=[dict(slot=i, item=kind, count=1)
                                for i, kind in enumerate(items, 1)], **kwargs)
    v.watch.coins = coins
    if items:
        v.watch.available.append(pb.ACTION_KIND_SELECT)
    if v.watch.selected:
        v.watch.available.append(pb.ACTION_KIND_USE)
    v.work.engineer.CopyFrom(v.work.shop)
    v.work.order.completed_today = completed
    if completed < 2:
        v.work.order.destination.CopyFrom(v.work.shop)
        v.work.order.stage = stage
    return v


def options(agent, view):
    f = update(agent, view)
    agenda = social.Company(convene=True)(f)
    return f, {g.name: g for g in agenda.goals}


@pytest.mark.parametrize("mode", inquiry.MODES)
def test_eligible_turn_takes_two_orders_and_rechecks_after_payment(mode):
    p = social.Perspective(conduct=mode)
    f, jobs = options(p, make())
    assert f.facts["contract"] and jobs["order"].priority == 28
    f, jobs = options(p, make(completed=1, coins=7, seq=2, works=2))
    assert f.facts["contract"] and "order" in jobs
    _, jobs = options(p, make(completed=2, coins=13, seq=3, works=3))
    assert "order" not in jobs
    assert jobs["procure"].recipe.steps[0].action.arguments == dict(
        operation="buy", item="MirrorCharm", max_spend=13)
    _, jobs = options(p, make(completed=2, coins=13, seq=4, works=3))
    assert p.inquiry.queries == 3


def test_materials_use_real_pockets_and_do_not_commit_to_second_payment():
    for mode in inquiry.MODES:
        p = social.Perspective(conduct=mode)
        f, jobs = options(p, make(items=["Glass"], coins=13, completed=2))
        operation, product = deal(f.facts["procure"])
        assert operation == "buy" and len(jobs["procure"].recipe.steps) == 1
        if mode == "frugal":
            assert product.item in ("SilverDust", "Copper")
        else:
            assert product.item == "MirrorCharm"
        f, jobs = options(p, make(items=["Glass"], coins=10, completed=2, seq=2))
        if mode == "purchase":
            assert "procure" not in jobs
        else:
            assert deal(f.facts["procure"])[1].item in ("SilverDust", "Copper")
        _, jobs = options(p, make(items=["Glass", "SilverDust"], coins=2, completed=2, seq=3))
        assert "procure" not in jobs
    _, jobs = options(social.Perspective(conduct="express"),
                      make(items=["Copper", "Glass", "SilverDust"]))
    step = jobs["procure"].recipe.steps[0].action
    assert step.name == "vigil.market" and step.arguments["operation"] == "make"
    assert step.arguments["max_spend"] == 3


def test_eligibility_and_priorities_respect_promises_emergencies_and_time():
    for v in [make(me=2), make(role="werewolf"), make(start=.55), make(wounded=True),
              make(phase="night"), make(said(2, "", mode="sight_rune")),
              make(said(2, "invite_bell", target=1), said(1, "accept_bell", target=2))]:
        f, jobs = options(social.Perspective(conduct="frugal"), v)
        assert not f.facts.get("contract") and "procure" not in jobs
    f, jobs = options(social.Perspective(conduct="frugal"),
                      make(items=["Bandage"], coins=13, people=[participant(2, wounded=True)]))
    assert jobs["rescue"].priority > jobs["procure"].priority
    f, jobs = options(social.Perspective(conduct="frugal"), make(coins=13, start=.7))
    assert "procure" not in jobs


@pytest.mark.parametrize("mode", social.CONDUCT)
def test_a_mirror_in_hand_can_follow_a_claim_but_only_check_after_targetable(mode):
    p = social.Perspective(conduct=mode)
    report = said(3, "report", 2)
    items = [inquiry.MIRROR]
    far = make(report, people=[participant(2, x=160)], items=items)
    f, jobs = options(p, far)
    assert jobs["follow_lead"].incident == "person.2" and "select_mirror" not in jobs
    near = make(report, people=[participant(2, x=128), participant(4)], items=items, seq=2)
    f, jobs = options(p, near)
    assert f.facts["check_ref"] == 2 and social.urgency(f) == 68
    assert "select_mirror" in jobs and "reflect" not in jobs
    faces = [participant(2, x=128, targetable=True), participant(4, targetable=True)]
    f, jobs = options(p, make(report, people=faces, items=items, selected=1, seq=3))
    assert jobs["reflect"].recipe.steps[0].action.arguments["target"] == 2
    assert social.urgency(f) == 72
    f, jobs = options(p, make(report, said(2, "", mode="sight_clear"), items=items, people=faces,
                              selected=1, seq=4))
    assert f.facts["check_ref"] == 4 and p.book.risk(2) == 0


def test_no_tracking_an_absent_or_anonymous_source():
    p = social.Perspective(conduct="express")
    for i, contacts in enumerate([[], [participant(42)], [participant(10000)], [participant(2, flying=True)]], 1):
        f, jobs = options(p, make(said(3, "report", 2), items=[inquiry.MIRROR],
                                  people=contacts, selected=1, seq=i))
        assert not f.facts.get("check_ref") and "follow_lead" not in jobs and "reflect" not in jobs
    with pytest.raises(ValueError):
        inquiry.Inquiry("oracle")


def test_newly_enabled_inspection_keeps_purchase_receipt_but_danger_still_preempts():
    p = social.Perspective(conduct="purchase")
    _, market = options(p, make(coins=13, completed=2))
    transaction = market["procure"]
    near = [participant(2, x=128, targetable=True)]
    selection, tasks = options(p, make(people=near, items=[inquiry.MIRROR], seq=2))
    focus = tasks["select_mirror"]
    ready, tasks = options(p, make(people=near, items=[inquiry.MIRROR], selected=1, seq=3))
    assert transaction.priority < 60 < social.urgency(selection) <= transaction.interrupt_floor
    assert focus.priority < social.urgency(ready) <= focus.interrupt_floor < 75
    assert tasks["reflect"].priority == transaction.interrupt_floor
