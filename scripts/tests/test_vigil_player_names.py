"""Cross-check the finite name table with the current public rosters."""
from pathlib import Path
import re
import sys

from actor_vigil.dialogue import Statement, interpret, vocabulary

sys.path.insert(0, str(Path(__file__).parents[1]))
from vigil_room import Window

NAMES = (
    "Илья Фадей Тихон Лука Тимофей Емельян Марта Дарья Алёна Савва Матвей Лавр "
    "Прохор Фрол Мирон Глеб Кузьма Данила Иней Лев Луна Ян Рада Влас Ива Тим"
).split()
OBJECTS = (
    "Илью Фадея Тихона Луку Тимофея Емельяна Марту Дарью Алёну Савву Матвея Лавра "
    "Прохора Фрола Мирона Глеба Кузьму Данилу Инея Льва Луну Яна Раду Власа Иву Тима"
).split()


def test_all_public_village_and_company_names_have_a_case_fixture():
    path = Path(__file__).parents[2] / "Agents Arena/Assets/FordFlat/FordVillageCouncil.cs"
    names = path.read_text(encoding="utf-8").split("CouncilNames = {", 1)[1].split("};", 1)[0]
    residents = re.findall(r'"([^"]+)"', names)
    assert len(NAMES) == len(OBJECTS) == 26
    assert set(residents) | set(Window().names(8)) | {"Иней"} == set(NAMES)


def test_ordinary_accusations_only_name_the_listed_person_and_never_become_sightings():
    for name, form in zip(NAMES, OBJECTS, strict=True):
        for marker in ("", " · 2"):
            lexicon = vocabulary({1: name + marker, 2: "Собеседник"})
            target = form + marker
            for opening in ("Подозреваю ", "Я подозреваю ", "Обвиняю ", "Я обвиняю "):
                note = interpret(opening + target + ".", lexicon)
                assert note == Statement("accuse", 1) and not note.first_hand
            for text in (
                f"Я не подозреваю {target}", f"Подозреваю {target}?", f"Подозреваю {target} и всех",
                f"Подозреваю {target}. Голосуйте!", f"«Подозреваю {target}»",
                f"Я видел, как {target} взял руну", f"Я не обвиняю {target}",
            ):
                assert interpret(text, lexicon) == Statement("unknown"), text


def test_resolve_case_forms_only_when_they_have_one_reading():
    for name, form in zip(NAMES, OBJECTS, strict=True):
        bare = "Подозреваю " + form
        one = vocabulary({2: name + " · 2"})
        assert interpret(bare, one) == Statement("accuse", 2)
        assert interpret(bare + " · 5", one) == Statement("unknown")
        two = vocabulary({2: name + " · 2", 5: name + " · 5"})
        assert interpret(bare, two) == Statement("unknown")
        for person in (2, 5):
            assert interpret(bare + f" · {person}", two) == Statement("accuse", person)
