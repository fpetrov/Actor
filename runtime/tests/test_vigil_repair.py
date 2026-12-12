from copy import deepcopy

import pytest

from actor_research import conversations, repair
from actor_vigil import clarification
from actor_vigil.dialogue import interpret, vocabulary
from actor_vigil.requests import listen


def script():
    people = [dict(ref=n, speech=[], events=[], evicted=0, dialogue="pause",
                   summary={"waits": {"conversation": .5}}) for n in (1, 2)]
    def post(author, voice, topic, meaning, number, reply=0, read=None, altered=False):
        sender, receiver = people[author-1], people[2-author]
        sender["speech"].append(dict(day=1, status="succeeded", topic=topic, choice=meaning, subject=0,
                                     voice=voice, target=3-author, audience=[3-author], reply=reply, alternate=altered))
        receiver["events"].append(dict(day=1, source=author, target=3-author, intent=read or meaning, subject=0,
                                       voice=voice, number=number, echo=False))
    post(1, "talk", "introduction", "invite_watch", 6, read="unknown", altered=True)
    post(2, "whisper", "request_repeat", "repeat", 11, reply=6)
    post(1, "whisper", "restate", "invite_watch", 8, reply=11)
    post(2, "whisper", "reply", "accept_watch", 18, reply=8)
    return people


def test_controlled_intervention_is_lexical_and_does_not_relabel_unknown_words_at_delivery():
    assert set(repair.FORMS) == set(clarification.SIMPLE)
    for label, variants in repair.FORMS.items():
        for i, text in enumerate(variants):
            assert repair.regional(label, i) == text and clarification.question(text)
            assert interpret(text, vocabulary({})).intent == "unknown"
            assert listen(text, vocabulary({})).intent in ("unknown", label)
    assert listen(repair.regional("invite_kit", 1), vocabulary({})).intent == "invite_kit"
    assert listen(repair.regional("invite_watch", 3), vocabulary({})).intent == "unknown"
    assert repair.settings("original")["wording"] is None
    with pytest.raises(ValueError):
        repair.settings("forged")


def test_delivery_is_independent_of_understanding_and_repair_uses_each_owners_ordinal():
    people = script()
    old = deepcopy(people)
    seen = conversations.exposure(people)
    assert seen["addressed"] == seen["reached"] == 4
    counts = repair.measure(people)
    assert counts["addressed_turns"] == 4 and counts["unaligned"] == 0
    assert counts["understood"] == 0 and counts["misread"] == 0
    for key in ("first_questions", "not_understood", "repeats", "rephrased", "recovered",
                "answered_questions", "pledges", "listening_s"):
        assert counts[key] == 1
    assert people == old


def test_multiple_identical_envelopes_are_excluded_only_from_bystander_estimates():
    people = script()
    people[0]["speech"][0]["voice"] = people[1]["events"][0]["voice"] = "whisper"
    seen = conversations.exposure(people)
    assert seen["audience_ambiguous"] == 2
    assert repair.measure(people)["recovered"] == 1
    people[1]["events"].pop()
    counts = repair.measure(people)
    assert counts["unaligned"] == 2 and counts["first_questions"] == counts["not_understood"] == 0


@pytest.mark.parametrize("change", ("wide", "label", "duplicate", "treatment", "changed"))
def test_direct_comparison_rejects_invalid_restatements(change):
    people = script()
    if change == "wide":
        people[0]["speech"][1]["voice"] = people[1]["events"][1]["voice"] = "talk"
    elif change == "label":
        people[0]["speech"][1]["choice"] = "invite_kit"
    elif change == "duplicate":
        people[1]["speech"][1]["reply"] = 6
    elif change == "treatment":
        people[1]["dialogue"] = "passing"
    else:
        people[0]["speech"][0]["alternate"] = False
    with pytest.raises(ValueError):
        repair.measure(people)


def test_interrupted_exchange_is_not_claimed_as_a_recovery():
    people = script()
    people[1]["events"][-1]["intent"] = "unknown"
    result = repair.measure(people)
    assert result["rephrased"] == 1 and result["recovered"] == 0 and result["pledges"] == 0
    people[0]["evicted"] = 1
    result = repair.measure(people)
    assert result["repeats"] == 0 and result["unaligned"] >= 2
