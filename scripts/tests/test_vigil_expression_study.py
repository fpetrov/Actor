from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_expression as study


def test_missing_first_or_second_distress_call_never_aligned_by_mismatched_clocks():
    # Seats 0 and 2 collide on their first line in the old bank, not the new one.
    observer = [[0, [0, 1], 1], [2, [0], 1]]
    assert study.bounds(False, "alarm", observer) == dict(
        lines=2, shared_intent=1, legacy_min=0, legacy_max=1, public_min=0, public_max=0)
    assert study.bounds(False, "alarm", [[0, [0, 1, 2], 3]])["public_min"] == 1
    with pytest.raises(ValueError):
        study.compare([["room", False, "alarm", observer, 1]])


def test_spatially_separated_warnings_are_not_listener_collisions():
    people = [dict(ref=i + 1, events=[], speech=[]) for i in range(4)]
    for i in (0, 2):
        people[i]["speech"].append(dict(status="succeeded", day=1, choice="danger", target=0,
                                        voice="call", revision=1))
        row = dict(source=i+1, day=1, intent="danger", target=0, voice="call", revision=2)
        people[i]["events"].append(dict(row, echo=True))
        people[i+1]["events"].append(dict(row, echo=False))
    def summary():
        return study.compare([(*key, n) for key, n in study.collect(people).items()])
    result = summary()
    assert result["room"]["street"]["legacy_min"] == 1
    assert result["listener"]["street"]["legacy_max"] == 0
    assert result["listener"]["all"]["lines"] == 2
    people[1]["events"].extend(people[3]["events"])
    assert summary()["listener"]["street"]["legacy_min"] == 1
    assert summary()["listener"]["street"]["public_max"] == 0
    people[2]["events"].clear()
    with pytest.raises(ValueError, match="Missing self-echo"):
        summary()


def test_formal_accusation_is_a_fixed_game_action():
    profiles = ((0, [0], 1), (1, [0], 1), (3, [0], 1))
    result = study.compare([["listener", True, "accuse", profiles, 4]])["listener"]["formal"]
    assert result["public_min"] == result["legacy_max"] == 8


@pytest.mark.parametrize("slots", [
    [], [[4, [0], 1]], [[1, [], 1]], [[1, [0], 2]], [[2, [0], 1], [2, [1], 1]],
    [[1, [0, 0], 1]], [[1, [0, 1], 1]], [[2, [14], 1]],
])
def test_impossible_exposures_are_rejected(slots):
    with pytest.raises(ValueError):
        study.bounds(True, "report", slots)


def test_distinguish_a_new_speaker_from_the_same_traveller_asking_for_help_again():
    rows = [["listener", False, "alarm", [[0, [0, 1], 2], [2, [0], 1]], 3],
            ["listener", True, "report", [[1, [0], 1], [2, [0], 1]], 4]]
    assert study.repeated_by(rows)["listener"] == dict(
        other_speakers=7, same_speaker=3, same_speaker_alarm=3)
    assert study.compare(rows)["listener"]["all"]["shared_intent"] == 10


def test_private_collection_requires_separate_observed_injuries_even_if_words_differ():
    people = [dict(ref=i + 1, events=[], speech=[]) for i in range(4)]
    for revision in (1, 5):
        people[0]["speech"].append(dict(status="succeeded", day=1, choice="alarm", target=0, trigger=1,
                                         topic="wounded", voice="call", revision=revision))
        people[0]["events"].append(dict(echo=True, day=1, source=1, target=0, intent="alarm",
                                         voice="call", revision=revision + 1))
    with pytest.raises(ValueError, match="new observed injury"):
        study.collect(people)
    people[0]["speech"][1]["trigger"] = 3
    assert study.collect(people)
