from types import SimpleNamespace as NS

import pytest

from actor_research import verdict
from actor_vigil import dialogue, pb
from actor_vigil.play import View


@pytest.mark.parametrize("old,neutral,expected", [
    ("На сходе изгнали оборотня", "На сходе изгнали монстра", ("village", "expelled")),
    ("Оборотень сравнялся с деревней числом голосов", "После изгнания деревня потеряла перевес голосов",
     ("monster", "parity")),
    ("К рассвету в деревне остались неперевязанные раны", "В деревне не осталось мирных жителей",
     ("monster", "fallen")),
    ("Заказы готовы, все жители пережили ночь", "Заказы готовы, утром нет новых погибших от ран",
     ("village", "ready")),
])
def test_ending_keeps_previous_receipts_without_assuming_species(old, neutral, expected):
    assert verdict.ENDINGS[old] == verdict.ENDINGS[neutral] == expected
    assert verdict.METRICS.count("ending_" + expected[1]) == 1


@pytest.mark.parametrize("tally,top", [
    ([0, 3, 2], (1,)), ([0, 2, 2, 1, 1], (1, 2)), ([2, 1, 1, 0, 0], ()), ([1, 1, 1, 0], ()),
    ([5, 0, 0, 0, 0, 0], ()), ([1, 1, 3, 1, 2, 0, 0], (2,)),
])
def test_plurality_and_abstention(tally, top):
    assert verdict.leaders(tally) == top


@pytest.mark.parametrize("tally,choices,answer", [
    ([1, 4, 2, 0], [1, 1, 1], "already_guaranteed"),
    ([3, 2, 2, 0], [0, 1, 1], "one_switch"),
    ([4, 1, 2, 0], [0, 0, 1], "several_switches"),
    ([0, 3, 3, 0], [1, 1, 1], "at_best_tie"),
    ([3, 3, 0, 0], [1, 1, 1], "outvoted"),
    ([2, 1, 5, 0], [2, 2, 1], "at_best_tie"),
    ([3, 3, 3, 0], [0, 2, 1], "one_switch"),
])
def test_holding_residents_fixed(tally, choices, answer):
    before = list(tally)
    assert verdict.bound(tally, choices, 1) == answer
    assert tally == before


def room():
    result = []
    for me, target in zip((2, 5, 6, 10), (10, 0, 10, 2), strict=True):
        ballot = dict(seats=[2, 3, 5, 6, 7, 9, 10], votes=[1, 0, 0, 0, 0, 0, 3],
                      self_ref=me, own=target, expelled=0, tied=False)
        result.append(dict(ref=me, verdict=dict(informal=me != 10, ending="fallen", day=1, works=2, ballot=ballot),
                           speech=[dict(day=1, voice="council", status="succeeded", choice="accuse", subject=target,
                                        informal=me != 10)] if target else [],
                           actions=[dict(goal="vote", day=1, ok=True, target=target)],
                           summary=dict(role="vampire" if me == 10 else "villager", result="monster")))
    return result


def test_subtract_owned_choices_after_the_match_only():
    players = room()
    verdict.check_assignment(players, "village")
    c = verdict.counts(players, 10)
    assert set(c) == set(verdict.METRICS)
    assert c["no_exile"] == c["one_switch"] == c["resident_correct"] == c["ready_at_loss"] == 1
    assert c["resident_abstain"] == c["controlled_correct"] == c["informal_correct"] == 2
    assert c["formal_mistakes"] == c["controlled_abstain"] == 1
    assert c["unverified_choices"] == c["resident_mistakes"] == 0
    players[0]["actions"] = []
    assert verdict.counts(players, 10)["unverified_choices"] == 1
    with pytest.raises(ValueError):
        verdict.check_assignment(players, "monster")
    with pytest.raises(ValueError):
        verdict.check_assignment(players, None)


def test_no_ballot_is_separate_from_voting_for_nobody():
    players = room()
    for p in players:
        p.update(speech=[], actions=[])
        p["verdict"]["ballot"] = None
    c = verdict.counts(players, 10)
    assert c["ending_fallen"] == 1
    assert c["verdicts"] == c["resident_abstain"] == c["outvoted"] == 0


@pytest.mark.parametrize("edit", [
    lambda p: p["verdict"].update(day=2),
    lambda p: p["verdict"].update(ending="repelled"),
    lambda p: p["verdict"].update(ballot=None),
    lambda p: p["verdict"]["ballot"].update(tied=True),
    lambda p: p["verdict"]["ballot"].update(self_ref=5),
    lambda p: p["verdict"]["ballot"].update(seats=[2, 2, 5, 6, 7, 9, 10]),
    lambda p: p["verdict"]["ballot"].update(votes=[2, 0, 0, 0, 0, 1, 0]),
    lambda p: p["verdict"]["ballot"].update(votes=[True, 0, 0, 0, 0, 0, 3]),
    lambda p: p["verdict"]["ballot"].update(own=2),
    lambda p: p["verdict"]["ballot"].update(expelled=10),
    lambda p: p["verdict"]["ballot"].update(own=3),
    lambda p: p["speech"][0].update(informal=False),
    lambda p: p["speech"][0].update(voice="talk"),
    lambda p: p["actions"][0].update(target=3),
])
def test_bad_receipts_and_conflicting_judgments_fail_closed(edit):
    players = room()
    edit(players[0])
    with pytest.raises(ValueError):
        verdict.counts(players, 10)


def test_public_totals_must_cover_all_owned_ballots():
    players = room()
    for p in players:
        p["verdict"]["ballot"]["votes"][-1] = 1
    with pytest.raises(ValueError, match="cannot account"):
        verdict.counts(players, 10)


def test_passive_observer_discards_names_and_does_not_record_unfinished_results():
    obs = verdict.Observer(False)
    f = NS(status="playing", boundary=("a", "one", "verdict"))
    w = pb.WatchObservation(stamp=dict(day=1, phase="voting"))
    c = pb.CouncilObservation(self=2, voted=True, own_choice=1, seats=[
        dict(number=i, person_ref=i+2, name="private", words="secret", votes=int(i <= 2))
        for i in range(1, 4)])
    v = View(4, w, pb.WorkObservation(), pb.NearbyObservation(), c)
    obs(f, v)
    with pytest.raises(ValueError):
        obs.export()
    w.stamp.phase = "verdict"
    obs(f, v)
    c.seats[0].votes = 0
    obs(f, v)
    f.status, f.outcome, w.stamp.phase = "terminated", "monster", "ended"
    w.result_text = "arbitrary notice"
    with pytest.raises(ValueError):
        obs(f, v)
    w.result_text = "К рассвету в деревне остались неперевязанные раны"
    obs(f, v)
    record = obs.export()
    assert record["ending"] == "fallen"
    assert record["ballot"]["votes"] == [1, 1, 0]
    assert record["ballot"]["own"] == 3
    assert "secret" not in str(record) and "private" not in str(record)
    f.boundary = ("b", "one", "verdict")
    with pytest.raises(ValueError):
        obs(f, v)


def test_opinion_does_not_change_witness_testimony_or_send_an_action_tag():
    names = {3: "Ян", 7: "Лев"}
    vocab = dialogue.vocabulary(names)
    for intent in ("accuse", "report", "mirror", "defend"):
        note = dialogue.Statement(intent, 7)
        plan = dialogue.Proposal(note, "council")
        button = plan.speak(names, 0, 1)
        opinion = plan.speak(names, 0, 1, informal=True)
        assert set(button) == set(opinion) == {"voice", "text"}
        assert dialogue.interpret(button["text"], vocab) == dialogue.interpret(opinion["text"], vocab) == note
        if intent == "accuse":
            assert button["text"] == "Под подозрением — Лев"
            assert opinion["text"] == "Мне кажется, это Лев."
        else:
            assert button == opinion
    with pytest.raises(ValueError):
        dialogue.Proposal(dialogue.Statement("accuse", 7), "council").speak({3: "ЛЕВ", 7: "Лев"}, 0, 1,
                                                                          informal=True)


def test_all_small_councils_against_a_direct_count_of_modified_ballot_slips():
    from itertools import product
    checked = 0
    for n in range(2, 6):
        # Seat 1 is marked. Seat n remains uncontrolled when there are three or more seats.
        options = [[choice for choice in range(n+1) if choice != voter] for voter in range(1, n+1)]
        for slips in product(*options):
            guests = slips[1:min(4, n-1) if n > 2 else n]
            original = [slips.count(i) for i in range(n+1)]
            changes = []
            draw = False
            for switches in product((False, True), repeat=len(guests)):
                new = list(slips)
                for index, switch in enumerate(switches, 1):
                    if switch:
                        new[index] = 1
                support = new.count(1)
                runner_up = max(new.count(i) for i in range(2, n+1))
                if support > new.count(0):
                    if support > runner_up:
                        changes.append(sum(switches))
                    if support == runner_up:
                        draw = True
            answer = "at_best_tie" if draw else "outvoted"
            if changes:
                answer = ("already_guaranteed", "one_switch", "several_switches")[min(min(changes), 2)]
            assert verdict.bound(original, guests, 1) == answer
            checked += 1
    assert checked == 4 + 27 + 256 + 3125
