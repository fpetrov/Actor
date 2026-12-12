"""Contact measurements are matched only after play, at the same authority observation."""
import pytest

from actor_research import stock
from actor_vigil import social, pb
from test_vigil_social import scene, KIT, participant, update


def party():
    def member(me, history):
        give = me == 1
        index = 11 if give else 6
        return dict(ref=me, stock=history, summary=dict(role="villager", waits={}, seconds=120.),
                    speech=[dict(choice="lay" if give else "spare", status="succeeded")],
                    events=[
                        dict(source=2, target=1, number=index-1, intent="spare", voice="whisper", revision=4, day=1),
                        dict(source=1, target=2, number=index, intent="lay", voice="aside", revision=5, day=1)],
                    actions=[dict(goal="share_give" if give else "share_take", stock_before=2 if give else 0,
                                  stock_delta=-1 if give else 1, revision=7 if give else 10, exchange_peer=3-me,
                                  day=1, promise=index, final_revision=9 if give else 11, ok=True)])
    return [member(1, [(2, 1, "supply", [2]), (3, 1, "supply", [2])]),
            member(2, [(2, 1, "need", [1]), (3, 1, "need", [1])])]


def test_same_subject_two_scopes_one_day():
    a, b = party()
    b["actions"].append(dict(goal="rescue", day=1, ok=True))
    result = stock.counts([a, b])
    assert result["subsequent_help"] == result["matched_exchanges"] == 1
    assert result["stock_pairs"] == result["talk_pairs"] == result["close_pairs"] == 1
    # Role scoring doesn't treat movement, contact or a drop as a gift.
    b["actions"][0]["ok"] = False
    result = stock.counts([a, b])
    assert result["successful_drops"] == 1
    assert result["matched_exchanges"] == result["subsequent_help"] == 0


def test_contact_never_uses_neighbouring_revisions_or_unilateral_visibility():
    a, b = party()
    b["stock"] = [(4, 1, "need", [1])]
    assert stock.contacts([a, b])["stock_pairs"] == 0
    b["stock"] = [(2, 1, "need", [])]
    assert stock.contacts([a, b]) == dict(stock_pairs=1, talk_pairs=0, close_pairs=0)
    b["stock"] = [(2, 1, "need", [-1])]
    assert stock.contacts([a, b]) == dict(stock_pairs=1, talk_pairs=1, close_pairs=0)
    b["stock"] = [(2, 1, "need", [1, -1])]
    with pytest.raises(ValueError):
        stock.contacts([a, b])


@pytest.mark.parametrize("invalid", ["missing", "who", "stock", "volume", "doubled", "order"])
def test_reject_partial_stock_or_invalid_receipts(invalid):
    a, b = party()
    match invalid:
        case "missing": del b["stock"]
        case "who": a["actions"][0]["exchange_peer"] = 1
        case "stock": b["actions"][0]["stock_delta"] = 0
        case "volume": a["events"][1]["voice"] = "talk"
        case "doubled": a["actions"] *= 2
        case "order": b["actions"][0]["revision"] = 6
    with pytest.raises(ValueError):
        stock.counts([a, b])


def test_probe_records_no_words_names_positions_or_other_pockets():
    p = social.Perspective(clock=lambda: 12.)
    view = scene(seq=43, people=[participant(2), participant(3, 190)], inventory=[{**KIT, "count": 2}])
    view.watch.available.append(pb.ACTION_KIND_DROP)
    frame = update(p, view)
    log = stock.Diary()
    log(frame, view)
    log(frame, view)
    assert log.rows == [(43, 1, "supply", [2, -3])]


def test_only_third_party_receipts_are_counted_as_overheard():
    a, b = party()
    visitor = dict(ref=4, stock=[], summary=dict(role="vampire", waits={}, seconds=80.),
                   speech=[], events=[a["events"][0]], actions=[])
    result = stock.counts([a, b, visitor])
    assert result["exchange_addressed"] == 2 and result["exchange_private"] == 1
    assert result["exchange_overheard"] == result["marked_overheard"] == 1
    visitor["events"].append(a["events"][1])
    with pytest.raises(ValueError, match="Third"):
        stock.counts([a, b, visitor])
