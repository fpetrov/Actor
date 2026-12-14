"""Checks for the short eight-player timing diagnostic."""
import json
from pathlib import Path
import sys

import pytest

from actor_vigil import dialogue as d, pb
sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_crowd_check as crowd


def fixture():
    guests = []
    for i in range(1, 9):
        w = pb.WatchObservation(stamp=dict(day=1, phase="day"))
        book = w.earshot
        book.self = i
        for ref in range(1, 9):
            book.participants.add(ref=ref, name="Тайна"+str(ref))
        age = 5.4 + i/10
        stream = book.recent
        stream.add(number=i, day=1, person=8, words="Есть идеи?", kind="talk", age=age)
        stream.add(number=i+1, day=1, person=1, target=8, kind="talk", age=age-.5,
                   words=d.SAYINGS["uncertain"][0])
        if i in (3, 4):
            stream.add(number=i+2, day=1, person=3, target=4, kind="aside", age=age-.8,
                       words=d.SAYINGS["invite_watch"][0])
        stream.add(number=i+len(stream), day=1, person=5, target=6, kind="whisper", age=age-1.2,
                   words=d.SAYINGS["invite_kit"][0])
        stream.add(number=i+len(stream), day=1, person=7, target=8, kind="talk", age=age-5.,
                   words=d.SAYINGS["invite_bell"][0])
        guests.append(w)
    return guests


def test_one_author_echo_counts_an_offer_and_only_a_local_listener_can_count_an_interruption():
    result = crowd.summary(fixture(), 8, 1, "Есть идеи?")
    assert result == dict(offers=2, offers_before_1_5s=2, close_offers=1, replies=1, from_first=1,
                          first_reply_s=.5, visitor_heard=2, visitor_close=0, listeners_with_close=1)
    assert not any(s in json.dumps(result, ensure_ascii=False) for s in ("Тайна", "идеи", "руны"))
    assert crowd.gaps([.9, .3]) == 0


@pytest.mark.parametrize("fault", [
    "duplicate", "missing", "time", "reverse", "outside", "private", "late", "ended", "gap", "roster", "nan",
])
def test_a_bad_anchor_or_a_leaked_aside_invalidates_the_whole_scene(fault):
    group = fixture()
    w = group[0]
    row = w.earshot.recent[0]
    match fault:
        case "duplicate": w.earshot.self = 2
        case "missing": row.words = "?"
        case "time": row.age = 4.99
        case "reverse": w.earshot.recent[1].age = 9
        case "outside": w.earshot.recent[2].person = 9
        case "private": w.earshot.recent[2].kind = "aside"
        case "late": row.age = 8.1
        case "ended": w.stamp.phase = "ended"
        case "gap": del w.earshot.recent[1]
        case "roster": del w.earshot.participants[-1]
        case "nan": w.earshot.recent[1].age = float("nan")
    with pytest.raises(ValueError):
        crowd.summary(group, 8, 1, "Есть идеи?")


def test_an_unheard_answer_does_not_count_even_when_its_author_spoke():
    group = fixture()
    del group[-1].earshot.recent[1]
    for r in group[-1].earshot.recent[1:]:
        r.number -= 1
    result = crowd.summary(group, 8, 1, "Есть идеи?")
    assert result["replies"] == result["from_first"] == 0
    assert result["first_reply_s"] is None


def opening():
    return dict(crowd.summary(fixture(), 8, 1, "Есть идеи?"), moved_48px=6)


@pytest.mark.parametrize("change", [
    dict(offers_before_1_5s=3), dict(close_offers=2), dict(replies=True), dict(first_reply_s=None),
    dict(first_reply_s=5), dict(first_reply_s=float("nan")), dict(from_first=2), dict(visitor_heard=0),
    dict(visitor_close=2), dict(visitor_close=1, listeners_with_close=0), dict(listeners_with_close=9),
    dict(moved_48px=8), dict(name="QuietSecret")])
def test_listener_totals_do_not_turn_into_author_counts_or_vice_versa(change):
    from vigil_home_results import crowd_opening
    assert crowd_opening(opening())
    assert crowd_opening(dict(opening(), replies=0, first_reply_s=None, from_first=0, visitor_heard=0))
    assert not crowd_opening(dict(opening(), **change))


@pytest.mark.parametrize("fault", ["one", "clone", "source", "entry", "profile", "both", "status", "extra", "private"])
def test_crowd_requires_the_same_build_observers_and_interpretation(fault):
    from copy import deepcopy
    import vigil_home_results as public

    config = dict(study="vigil.crowd.v1", build=dict(assembly="a"*64, executable="b"*64),
                  profiles=[str(i)*64 for i in range(7)], seed=2632, guests=8, channels="personal",
                  seconds=5, prompts=["open", "named"], close_s=.6)
    report = dict(config_sha256=crowd.files.digest(config), results=dict(open=opening(), named=opening()))
    source = {k: "d"*64 for k in public.CROWD_SOURCES}
    manifest = dict(files_sha256={"config.json": "e"*64, "report.json": "f"*64}, source_sha256=source)
    first, second = public.CROWD
    entries, manifests, configs, reports = [{name: deepcopy(row) for name in public.CROWD}
                                           for row in (dict(status="pilot"), manifest, config, report)]
    b = manifests[second]["source_sha256"]
    b.update({k: "c"*64 for k in public.CROWD_POLICY})
    public.verify_crowd(entries, manifests, configs, reports)
    match fault:
        case "one": del configs[first]
        case "clone": b.update(source)
        case "source": b["__main__"] = "c"*64
        case "entry": entries[first]["entry_code"] = "c"*40
        case "profile": configs[first]["profiles"].reverse()
        case "both":
            for name in public.CROWD:
                configs[name]["seconds"] = 4
                reports[name]["config_sha256"] = crowd.files.digest(configs[name])
        case "status": entries[first]["status"] = "panel"
        case "extra": manifests[second]["files_sha256"]["route.json"] = "f"*64
        case "private": reports[second]["results"]["named"]["words"] = "QuietSecret"
    with pytest.raises(ValueError, match="eight-seat"):
        public.verify_crowd(entries, manifests, configs, reports)


def test_only_safe_aggregate_reasons_reach_a_failed_opening():
    from types import SimpleNamespace as Data
    def event(status, reason):
        return Data(result=Data(status=status, reason=reason))
    reports = [event("failed", "session_disconnected"), event("failed", "session_disconnected"),
               event("cancelled", "participation_cancelled"), Data(result=None),
               event("failed", "a private reason"), event("failed", "a_name")]
    assert crowd.stopped(reports) == {"session_disconnected": 2, "missing": 1, "other": 2}


@pytest.mark.parametrize("change", ("normal", "fewer", "round", "phase", "owner"))
async def test_host_must_observe_the_same_full_lobby_again_after_seating(monkeypatch, change):
    from types import SimpleNamespace as Data
    def lobby(revision, host=True):
        return Data(host=host, players=8, stamp=Data(round=1, phase="lobby", revision=revision))
    current = lobby(10)
    updated = lobby(11)
    if change == "fewer":
        updated.players = 7
    if change == "round":
        updated.stamp.round += 1
    if change == "phase":
        updated.stamp.phase = "day"
    if change == "owner":
        updated.host = False

    async def observe(session, predicate, *, timeout):
        assert session == 3 and timeout == 4
        assert not predicate(current) and predicate(updated)
        return updated
    monkeypatch.setattr(crowd.local, "state", lambda s: current if s == 3 else lobby(20, False))
    monkeypatch.setattr(crowd.local, "wait_watch", observe)
    if change == "normal":
        await crowd.ready_owner(range(8))
    else:
        with pytest.raises(RuntimeError):
            await crowd.ready_owner(range(8))
