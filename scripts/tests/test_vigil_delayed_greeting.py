"""Only the visitor knows what it heard. An old name or a supplied total is not proof."""
from pathlib import Path
import sys

import pytest

from actor_research import artifacts
from actor_vigil import dialogue, pb
sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_delayed_greeting as lab
import vigil_home_results as checks


def views(replies=()):
    result = []
    for i in [1, 2, 6, 3]:
        w = pb.WatchObservation(stamp=dict(day=1, phase="day"))
        w.earshot.self = i
        for ref in [1, 2, 6, 3]:
            w.earshot.participants.add(ref=ref, name="Участник" + str(ref))
        recent = w.earshot.recent
        recent.add(number=1, person=3, kind="talk", day=1, words=lab.GREETING, age=7.5)
        for j in replies:
            recent.add(number=len(recent) + 1, person=j, target=3, kind="talk", day=1, age=5.5,
                       words=dialogue.SAYINGS["hello"][0])
        result.append(w)
    return result


def test_do_not_infer_delivery_from_self_echoes_or_the_number_of_bystanders():
    assert lab.opening(views(), 3) == dict(own_ms=[], visitor_ms=[])
    group = views([1, 2, 6])
    del group[-1].earshot.recent[-1]
    assert lab.opening(group, 3) == dict(own_ms=[2000]*3, visitor_ms=[2000]*2)


@pytest.mark.parametrize("problem", ["first", "missing", "dup", "caller", "age", "end", "role", "earlier", "voice"])
def test_reject_incomplete_or_unrelated_histories(problem):
    group = views([1])
    row = group[0].earshot.recent
    if problem == "first":
        del row[0]
    if problem == "missing":
        del row[1]
    if problem == "dup":
        row.add().CopyFrom(row[1])
    if problem == "caller":
        group.append(group[0])
    if problem == "age":
        row[0].age = 6
    if problem == "end":
        group[1].stamp.phase = "discussion"
    if problem == "role":
        del group[2].earshot.participants[0]
    if problem == "earlier":
        row[1].age = 7.6
    if problem == "voice":
        row[1].kind = "aside"
    with pytest.raises(ValueError):
        lab.opening(group, 3)


def pair():
    entries, manifests, configs, reports = {}, {}, {}, {}
    for k, name in enumerate(checks.DELAYED):
        cfg = configs[name] = dict(study="vigil.delayed.v1", build=dict(assembly="a"*64, executable="b"*64),
                                   profiles=[s*64 for s in "abc"], seed=2632, guests=4, channels="personal",
                                   gaps_ms=list(lab.GAPS), end_ms=7300, prompt="hello")
        sources = {m: "a"*64 for m in checks.DELAYED_SOURCES}
        sources["actor_vigil.neighbours"] = str(k)*64
        entries[name] = dict(status="pilot")
        manifests[name] = dict(source_sha256=sources, files_sha256={"config.json": "b"*64, "report.json": "c"*64})
        reports[name] = dict(config_sha256=artifacts.digest(cfg), logs_sha256="c"*64,
                             totals=dict(rooms=2, guests=8, guest_errors=0, authority_errors=0, affected_rooms=0),
                             results={str(g): dict(youngest_ms=g, oldest_ms=g+80, own_ms=[g+110], visitor_ms=[g+120],
                                                   moved=2) for g in lab.GAPS})
    return entries, manifests, configs, reports


@pytest.mark.parametrize("fault", ["leak", "time", "earlier", "inversion", "extra", "seat", "build", "source",
                                   "logs", "count", "missing", "address"])
def test_keep_the_cohort_and_its_only_policy_difference(fault):
    items = pair()
    checks.verify_delayed(*items)
    _, manifests, configs, reports = items
    name = checks.DELAYED[1]
    row = reports[name]["results"]["1200"]
    if fault == "leak":
        row["person"] = 1
    if fault == "time":
        row["visitor_ms"] = [True]
    if fault == "earlier":
        row["own_ms"] = [120]
    if fault == "inversion":
        row["youngest_ms"] = 1745
    if fault == "extra":
        row["visitor_ms"].append(1800)
    if fault == "seat":
        row["moved"] = 4
    if fault == "build":
        configs[name]["build"]["assembly"] = "d"*64
    if fault == "source":
        manifests[name]["source_sha256"]["__main__"] = "e"*64
    if fault == "logs":
        reports[name]["totals"]["authority_errors"] = 1
    if fault == "count":
        reports[name]["totals"]["rooms"] = 1
    if fault == "missing":
        del configs[name]
    if fault == "address":
        reports[name]["results"]["1800"]["visitor_ms"] = ["Имя"]
    with pytest.raises(ValueError):
        checks.verify_delayed(*items)
