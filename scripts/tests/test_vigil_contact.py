"""Check the interpretation of local contact, movement and interruption."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_contact as study


def result():
    return dict(contact=dict(initial="near", final="near", samples=45, reunions=1, near=10., apart=1.5,
                             unseen=.4, excluded=.1), jobs=2, attempts=2, arrivals=1, stopped=0, displacement=95.,
                volunteer=True, only_volunteer=True, overheard=2, alert=False, released=False, cards=4)


def test_parting_requires_an_interruption_and_no_further_attempt():
    data = dict(result(), attempts=1, arrivals=0, stopped=1, released=True)
    study.validate("parting", data)
    for change in (dict(attempts=2), dict(released=False), dict(alert=True), dict(stopped=0), dict(cards=3)):
        with pytest.raises(RuntimeError):
            study.validate("parting", dict(data, **change))


def test_motion_alone_cannot_establish_reunion_and_interrupt_requires_a_danger():
    sample = result()
    study.validate("companion", sample)
    sample["contact"]["reunions"] = 0
    study.validate("standard", sample)
    with pytest.raises(RuntimeError):
        study.validate("companion", sample)
    sample.update(arrivals=0, alert=True)
    with pytest.raises(RuntimeError):
        study.validate("warning", sample)
    sample.update(stopped=1)
    study.validate("warning", sample)
    with pytest.raises(RuntimeError):
        study.validate("standard", sample)


@pytest.mark.parametrize("delta", [dict(near=9.), dict(unseen=.9), dict(samples=True), dict(samples=0),
                                   dict(initial="apart"), dict(near=9.5, excluded=.6), dict(reunions=25)])
def test_reject_inconsistent_contact_windows(delta):
    example = result()
    example["contact"].update(delta)
    with pytest.raises(RuntimeError):
        study.validate("companion", example)
