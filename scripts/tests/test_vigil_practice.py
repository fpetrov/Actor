"""Home policy checks use receipts from one installed draw and a closed set of public counters."""
import asyncio
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_home_results as public
import vigil_practice as practice


def street(name="hello", **kwargs):
    _, event, seed = practice.CASES[name]
    group = name.startswith(("kit-", "first-"))
    answers = int(event in ("hello", "chat", "resume", "quick", "passing"))
    accepted = int(event not in ("packed", "short", "hello", "resume", "passing")) + int(event == "detour")
    counters = dict(answers=answers, accepted=accepted)
    r = dict(case=event, seed=seed, recipients=3, echoes=1, first_addressed=group, local_effects=[],
             first_replied=group, delay_s=.65, contact_px=10, local_counts=counters, private="QuietSecret")
    if group:
        counters.update(declined=int(event == "short"), ready=int(event == "packed"))
        if event != "walk":
            r.update(starting_coins={"short": 1, "packed": 0, "kit": 3}[event], carried_kit=event == "packed",
                     answer={"short": "decline", "packed": "ready"}.get(event), other_answers=0)
    if event in ("chat", "quick", "resume"):
        r.update(typing_px=0, resumed_px=57, waited_s=1.9 if event == "quick" else 3.1)
    if event in ("chat", "quick", "walk", "named"):
        r.update(released=True, leader_px=91, volunteer_px=55, gap_px=39, same_speaker=True, local_effects=["walked"])
    if event in ("mill", "detour", "cancel"):
        r.update(arrived=True, start_px=280, caller_px=23, volunteer_px=34, same_speaker=True, released_px=83)
        r.update(local_effects=[] if event == "cancel" else ["at_place"])
    if event == "kit":
        r.update(remaining_coins=0, stocked=True, reported=True, local_effects=["bandage"])
    if event == "bell":
        r.update(caller=True, council=True, local_effects=["bell"])
    if event == "order":
        r.update(delivered=True, local_effects=["order"])
    return {**r, **kwargs}


def sighting(**kwargs):
    return {**dict(seed=2632, baseline=False, near=False, invited=False, council=True, private_sights=1, public_council=1,
                   other_sights=0, day=["call"], public=True, heard_by_listener=True, heard_by_actor=True,
                   witness_called=False,
                   distances_px=[12, 221, 311], delay_s=2.15), **kwargs}


def pursuit(**kwargs):
    return {**dict(seed=2620, baseline=False, place="workshop", follow=True, observations=74, initial_px=45,
                   start_to_door_px=16, briefing=False,
                   pursuit_px=340, visible_pursuit_px=148, first_motion_s=.25, max_motion_px=354,
                   farthest_from_starting_beast_px=387, mobile=dict(observed_s=12, longest_still_s=.37),
                   near_beast=dict(observed_s=2.6, longest_still_s=.13),
                   near_workshop=dict(observed_s=.13, longest_still_s=0)), **kwargs}


def questions():
    return dict(schema="vigil.local-debrief.v1", scripted=True, seed=2602,
                councils=[dict(confirmed=True, day=1, human=3, agents=[1, 1, 0], residents=2)],
                exchanges=[dict(confirmed=True, day=1, invitations=3, continued=0, unknown=0,
                                next_within_9s=2, reply_phrases=1, quiet=1)],
                windows=[[dict(intent="compare", delay_s=1.53)], [], [dict(intent="ready", delay_s=8.9)]])


def test_practice_draws_are_not_counted_as_paired_matches():
    assert len(practice.CASES) == 37
    assert sum(spec[0] == "rehearsal" for spec in practice.CASES.values()) == 2
    assert {spec[1] for spec in practice.CASES.values() if spec[0] == "street"} == set(practice.street.OFFERS)
    for name, (group, _, _) in practice.CASES.items():
        if group == "street":
            m = practice.assess(name, street(name))
            assert "QuietSecret" not in str(m)
            public.verify({name: m}, {name: list(practice.CASES[name])})


@pytest.mark.parametrize("name,field,value", [
    ("chat", "same_speaker", 1), ("quick", "waited_s", 2.5), ("chat", "waited_s", 2.99),
    ("cancel", "released_px", 280), ("detour", "accepted", 1), ("kit-short", "declined", False),
    ("first-vampire-kit", "first_replied", False), ("order", "delivered", False),
    ("hello", "answers", 0), ("bell", "caller", None), ("named", "local_effects", ["QuietSecret"]),
    ("walk", "contact_px", []), ("kit", "delay_s", float("nan")), ("passing", "answers", True),
])
def test_public_fields_are_checked_independently_of_the_seal(name, field, value):
    row = practice.assess(name, street(name))
    row[field] = value
    with pytest.raises(ValueError, match="public home"):
        public.verify({name: row}, {name: list(practice.CASES[name])})


@pytest.mark.parametrize("name", ["questions-first", "questions-second", "herbalist-patrol",
                                  "herbalist-workshop", "herbalist-shop", "sight-far", "sight-near",
                                  "sight-invited"])
def test_nested_public_counts_require_exact_shape_and_consistency(name):
    group, event, seed = practice.CASES[name]
    if group == "rehearsal":
        record = dict(questions(), seed=seed)
    elif group == "escape":
        patrol = event == "patrol"
        record = pursuit(seed=seed, briefing=patrol, initial_post="workshop", start_to_door_px=120 if patrol else 18,
                         place="workshop" if patrol else event)
    else:
        record = sighting(seed=seed, invited=event == "invited", near=event != "far")
        if event == "invited":
            record.update(trip=dict(start_px=115, moved_px=78, accepted=1, altar=1, waited_s=2.1))
    row = practice.assess(name, record)
    case = {name: list(practice.CASES[name])}
    public.verify({name: row}, case)
    if group == "rehearsal":
        row["next_s"] = [None] * 3
    elif group == "escape":
        row["near_beast"]["longest_still_s"] = 2.5
    elif event == "invited":
        row["trip"]["message"] = "QuietSecret"
    else:
        row["distances_px"][1] = 76
    with pytest.raises(ValueError, match="public home"):
        public.verify({name: row}, case)


@pytest.mark.parametrize("name,change", [
    ("hello", {"first_replied": 0}), ("hello", {"recipients": 2}), ("hello", {"delay_s": float("nan")}),
    ("chat", {"waited_s": 2.99}), ("quick", {"waited_s": 2.5}), ("quick", {"typing_px": 32}),
    ("quick", {"same_speaker": False}), ("resume", {"resumed_px": 51}), ("walk", {"gap_px": 46}),
    ("named", {"leader_px": 89}), ("walk", {"volunteer_px": 27}), ("walk", {"released": False}),
    ("kit", {"stocked": False}), ("kit", {"reported": False}), ("kit", {"remaining_coins": False}),
    ("first-wolf-kit", {"seed": 2609}), ("first-vampire-walk", {"first_replied": False}),
    ("kit-funded", {"first_addressed": False}), ("kit-funded", {"starting_coins": 1}),
    ("kit-short", {"carried_kit": True}), ("kit-short", {"answer": "ready"}),
    ("kit-packed", {"other_answers": 1}), ("kit-packed", {"answer": "decline"}),
    ("kit", {"local_effects": []}), ("cancel", {"local_effects": ["walked"]}),
    ("chat", {"local_effects": ["walked", "walked"]}), ("order", {"local_effects": ["Secret"]}),
    ("kit-short", {"local_counts": dict(answers=0, accepted=0, declined=0, ready=1)}),
    ("detour", {"same_speaker": False}), ("mill", {"start_px": 100}), ("mill", {"caller_px": 41}),
    ("cancel", {"released_px": 15}), ("order", {"delivered": False}), ("bell", {"caller": False}),
])
def test_require_delivery_and_action_for_each_street_case(name, change):
    with pytest.raises(ValueError):
        practice.assess(name, street(name, **change))


@pytest.mark.parametrize("change", [dict(near=True), dict(council=False), dict(baseline=True),
                                    dict(heard_by_actor=False), dict(heard_by_listener=1), dict(public=False),
                                    dict(other_sights=1), dict(distances_px=[59, 62, 225]), dict(delay_s=6.1),
                                    dict(day=["aside"]), dict(day=["call", "talk"]), dict(public_council=2)])
def test_only_the_witness_reports_a_person_in_both_phases(change):
    # A moving witness may reach normal voice range before speaking.
    assert practice.assess("sight-far", sighting(day=["talk"]))["day"] == "talk"
    with pytest.raises(ValueError):
        practice.assess("sight-far", sighting(**change))


@pytest.mark.parametrize("change", [dict(start_px=77), dict(start_px=145), dict(moved_px=38), dict(accepted=True),
                                    dict(accepted=0), dict(altar=0), dict(waited_s=1.99), dict(waited_s=4.1)])
def test_invited_witness_has_to_travel_before_the_collection(change):
    trip = dict(start_px=115, moved_px=78, accepted=1, altar=1, waited_s=2.1)
    row = sighting(seed=2614, near=True, invited=True, trip=dict(**trip, private="Secret"), distances_px=[38, 107, 380])
    assert practice.assess("sight-invited", row)["trip"] == trip
    with pytest.raises(ValueError):
        practice.assess("sight-near", row)
    row["trip"].update(change)
    with pytest.raises(ValueError):
        practice.assess("sight-invited", row)


@pytest.mark.parametrize("change", [dict(seed=2632), dict(follow=False), dict(place="shop"), dict(observations=1),
                                    dict(visible_pursuit_px=60), dict(first_motion_s=2.5), dict(max_motion_px=100),
                                    dict(near_workshop=dict(observed_s=0, longest_still_s=0)),
                                    dict(briefing=True), dict(start_to_door_px=46),
                                    dict(mobile=dict(observed_s=12, longest_still_s=2.5)),
                                    dict(near_beast=dict(observed_s=7, longest_still_s=3)),
                                    dict(mobile=dict(observed_s=12, longest_still_s=13))])
def test_the_workshop_probe_requires_an_observed_pursuit(change):
    assert practice.assess("herbalist-workshop", pursuit())["initial_px"] == 45
    with pytest.raises(ValueError):
        practice.assess("herbalist-workshop", pursuit(**change))


def test_pursuit_after_patrol_cannot_stand_in_for_a_doorway_or_return_from_shop():
    displaced = pursuit(seed=2614, briefing=True, start_to_door_px=142,
                        near_workshop=dict(observed_s=0, longest_still_s=0))
    assert practice.assess("herbalist-patrol", displaced)["briefing"]
    for field, value in {"briefing": False, "start_to_door_px": 18, "seed": 2620}.items():
        with pytest.raises(ValueError):
            practice.assess("herbalist-patrol", {**displaced, field: value})
    shop = pursuit(seed=2632, place="shop", start_to_door_px=200, initial_post="workshop")
    assert not practice.assess("herbalist-shop", shop)["briefing"]
    for field, value in {"initial_post": "shop", "near_workshop": displaced["near_workshop"]}.items():
        with pytest.raises(ValueError):
            practice.assess("herbalist-shop", {**shop, field: value})


def test_silence_and_incidental_responses_do_not_become_replies():
    r = questions()
    assert practice.assess("questions-first", r) == dict(guest=3, agents=[1, 1, 0], residents=2, reply_phrases=1,
                                                         next_s=[1.53, None, 8.9])
    with pytest.raises(ValueError):
        practice.assess("questions-second", r)
    r["windows"][-1][0]["delay_s"] = 9.1
    with pytest.raises(ValueError):
        practice.assess("questions-first", r)


@pytest.mark.parametrize("change", [dict(unknown=1), dict(quiet=True), dict(confirmed=False),
                                    dict(continued=1), dict(reply_phrases=2), dict(next_within_9s=0)])
def test_council_receipts_must_agree(change):
    r = questions()
    r["exchanges"][0].update(change)
    with pytest.raises(ValueError):
        practice.assess("questions-first", r)


@pytest.fixture
def experiment(tmp_path, monkeypatch):
    monkeypatch.setattr(practice, "CASES", {name: practice.CASES[name] for name in ("hello", "walk")})
    monkeypatch.setattr(practice.vigil_checks, "check_runtime", lambda *args, **kwargs: None)
    monkeypatch.setattr(practice.vigil_study, "identify", lambda _: dict(assembly="a"*64, executable="b"*64))
    monkeypatch.setattr(practice.vigil_matrix, "source", lambda: "c"*64)
    root, public = tmp_path / "private", tmp_path / "public"
    game = Path("LocalOnly")
    ran = []

    async def exercise(name, folder, player):
        ran.append(name)
        assert (root / "plan.json").is_file()
        folder.mkdir()
        (folder / "private-Secret.log").write_text("VIGIL_STUDY seeded-v1\nVIGIL_CHANNELS 7\nSecret\n")
        for seat in range(1, 5):
            (folder / f"seat-{seat}.log").write_text("Secret\n")
        practice.files.save(folder / "street.json", street(name))

    monkeypatch.setattr(practice, "exercise", exercise)

    def run(*names):
        asyncio.run(practice.run(root, game, names))

    def score():
        practice.score(root, game, public)

    return root, public, ran, run, score


def test_independent_shards_recheck_each_case_and_export_only_counters(experiment, monkeypatch):
    root, public, ran, run, score = experiment
    for names in ((), ("hello", "hello"), ("unknown",)):
        with pytest.raises(ValueError):
            run(*names)
    assert not root.exists()
    run("walk")
    with pytest.raises(ValueError):
        score()
    assert not public.exists()
    run("hello", "walk")
    run("walk", "hello")
    assert ran == ["walk", "hello"]
    score()
    practice.files.verify(public)
    report = practice.files.read_json(public / "report.json")
    assert report["totals"]["rooms"] == 2 and report["totals"]["guests"] == 8
    for path in public.iterdir():
        assert all(tag not in path.read_text() for tag in (str(root.parent), "Secret", "LocalOnly"))
    monkeypatch.setattr(practice.vigil_matrix, "source", lambda: "d"*64)
    with pytest.raises(ValueError):
        run("walk")
    assert ran == ["walk", "hello"]


@pytest.mark.parametrize("file", ["seat-3.log", "street.json", "verified.json", "private-Secret.log"])
@pytest.mark.parametrize("tamper", ["bytes", "symlink"])
def test_receipts_commit_to_full_private_data_and_direct_files(experiment, file, tamper):
    root, public, ran, run, score = experiment
    run("walk", "hello")
    target = root / "hello" / file
    if tamper == "symlink":
        original = target.rename(root / "old")
        target.symlink_to(original)
    elif file == "verified.json":
        target.write_text("{}")
    else:
        target.write_bytes(target.read_bytes() + b"\n")
    for attempt in (lambda: run("hello"), score):
        with pytest.raises((RuntimeError, ValueError)):
            attempt()
    assert ran == ["walk", "hello"] and not public.exists()


def test_reuse_of_one_process_log_cannot_inflate_the_cohort(experiment):
    root, public, _, run, score = experiment
    run("hello", "walk")
    target = root / "hello" / "seat-1.log"
    target.unlink()
    os.link(root / "walk" / "seat-1.log", target)
    with pytest.raises(ValueError, match="already used"):
        score()
    assert not public.exists()


def test_interrupted_room_is_never_restarted_in_place(experiment):
    root, public, ran, run, score = experiment
    run("hello")
    (root / "walk").mkdir()
    with pytest.raises(ValueError):
        run("walk")
    with pytest.raises(ValueError):
        score()
    assert ran == ["hello"] and not public.exists()


@pytest.mark.parametrize("witness,other", [(True, False), (False, True), (False, False), (True, True)])
def test_scripted_caller_cannot_take_credit_for_the_volunteers_bell(witness, other):
    from types import SimpleNamespace
    a, b = [SimpleNamespace(at_council=True, called_by_self=flag) for flag in (witness, other)]
    if witness == other:
        with pytest.raises(RuntimeError):
            practice.sight.caller_receipt(a, b)
    else:
        assert practice.sight.caller_receipt(a, b) is witness
        a.at_council = False
        with pytest.raises(RuntimeError):
            practice.sight.caller_receipt(a, b)

@pytest.mark.parametrize("event", ["last", "spare"])
def test_bandage_is_delivered_to_the_requester_or_kept_when_there_is_no_spare(event):
    spare = int(event == "spare")
    case = "share-" + event
    row = dict(event=event, seed=2632, start=1 + spare, response="lay" if spare else "no_spare",
               heard=2, replies=1, delay_s=.74, contact_px=8.9, kept=1, received=spare,
               others=0, unclaimed=0, requested=1, accepted=spare, declined=1 - spare, laid=spare,
               private="QuietSecret")
    out = practice.assess(case, row)
    cases = {case: list(practice.CASES[case])}
    public.verify({case: out}, cases)
    with pytest.raises(ValueError, match="public home"):
        public.verify({case: dict(out, received=1-spare)}, cases)
    assert out == dict(heard=2, replies=1, delay_s=.74, contact_px=8.9, start=1 + spare, kept=1,
                       received=spare, laid=spare)
    for key, value in dict(event="other", seed=2614, start=2 - spare, response="no_spare" if spare else "lay",
                           heard=1, replies=2, delay_s=3.01, contact_px=11.1, kept=True, received=1 - spare,
                           others=1, unclaimed=1, requested=0, accepted=1-spare, declined=spare, laid=1-spare).items():
        with pytest.raises(ValueError):
            practice.assess(case, {**row, key: value})


def test_a_promise_requires_a_matching_recent_direct_question_in_each_listeners_own_tail():
    from actor_vigil import dialogue, pb
    from vigil_share_check import LINE, heard
    w = pb.WatchObservation()
    ask = w.earshot.recent.add(number=19, day=1, person=3, target=1, kind="whisper", words=LINE, age=2.)
    answer = w.earshot.recent.add(number=20, day=1, person=1, target=3, kind="whisper", age=1.3,
                                words=dialogue.SAYINGS["lay"][0])
    names = dialogue.vocabulary({})
    assert heard(w, names, 3, 1) == [("lay", .7)]
    answer.kind = "talk"
    with pytest.raises(RuntimeError):
        heard(w, names, 3, 1)
    answer.kind, answer.target = "whisper", 2
    with pytest.raises(RuntimeError):
        heard(w, names, 3, 1)
    answer.target, ask.target = 3, 0
    assert heard(w, names, 3, 1) == []
    ask.target, answer.day = 1, 2
    assert heard(w, names, 3, 1) == []
    answer.day, answer.number = 1, 17
    assert heard(w, names, 3, 1) == []
