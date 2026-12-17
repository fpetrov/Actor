"""Ground free-form council speech in each player's own observations."""
from __future__ import annotations

import re

from .dialogue import normalize, LANDMARKS, MILL
from . import pb
from .play import distance


PLACES = {**LANDMARKS, "altar": "у алтаря"}
_PLACE_WORDS = {
    "shop": r"лавк\w*|торговц\w*",
    "engineer": r"инженер\w*",
    "belfry": r"звонниц\w*|колокол\w*",
    "mill": r"мельниц\w*",
    "altar": r"алтар\w*",
}
_LOCATION = re.compile(
    r"(?<!\w)(?:у|около|возле|рядом с|из(?:-за)?|между|за|под|к|от|в|на)\s+[«\"]?"
    r"(?P<first>[а-я-]+)"
)
# Ordinary phrases following prepositions do not pinpoint an incident.
_NON_LOCATION = {
    "меня", "тебя", "него", "нее", "нас", "вас", "них", "всех", "себя", "себе", "собой",
    "этом", "эту", "этот", "этого", "этой", "том", "тот", "той", "то", "тому", "тех",
    "кем", "кого", "тебе", "нам", "вам", "ним", "ней", "мной", "тобой", "самого",
    "тем", "случае", "момент", "течение", "итоге", "конце", "ночь", "ночью", "темноте",
    "тумане", "форме", "ходе", "начале", "последний", "живых", "деревне", "деревню",
    "ту", "каждый", "самом", "обычном", "своем", "своей", "всякий", "всяком", "другом", "первый", "второй",
    "лесу", "лес", "кустах", "стороне", "округе", "одном", "любой", "голосовании", "сходе",
    "сход", "этим", "обороне", "друг", "друга", "опасности", "укрытии", "укрытие",
    "прочих", "голос", "счет", "кого-то", "свидетелей", "людей", "животное",
}
_TIME = re.compile(r"\b(?:[0-9]{1,2}:[0-9]{2}|в [0-9]{1,2}(?:\s+час\w*)?|(?:в|к) полночь)\b")
_HEALING = re.compile(r"\b(?:лечил[аи]?|вылечил[аи]?|исцелил[аи]?|перевязал[аи]?|"
                      r"оказал[аи]? помощь|наложил[аи]? повязку)\b")
_FIRST_PERSON = re.compile(r"\bя\b")
_OPINION_OR_NEGATION = re.compile(
    r"\b(?:не|мог\w*|вроде|кажется|предполагаю|если|по словам|говорил\w*|говорят|сказал\w*)\b"
)
_GEAR = {
    "Bandage": r"повязк\w*|бинт\w*",
    "Crossbow": r"арбалет\w*",
    "AshSeal": r"(?:пепельн\w* )?печат\w*",
    "Bolt": r"болт\w*",
    "Snare": r"сил[ко]\w*",
    "Oil": r"масл\w*",
    "Bread": r"хлеб\w*",
    "MirrorCharm": r"зеркал\w*|стекл\w* личин\w*",
    "SunPowder": r"светосфер\w*",
    "WispSalt": r"соль|соли|солью",
}
_EQUIP = re.compile(r"\b(?:возьми\w*|возьмем|бер[ие]\w*|принес\w*|захват\w*|прихват\w*|"
                    r"у меня (?:есть|был\w*)|я (?:возьму|взял\w*|несу|взял[аи]?))\b")
_UNKNOWN_GEAR = re.compile(r"\b(?:отмычк\w*|фонар(?!щик)\w*|меч\w*|пистолет\w*|"
                          r"дробовик\w*|раци[яиюей]\w*|телефон\w*)\b")


def near_landmark(view):
    places = [(name, getattr(view.work, name)) for name in ("shop", "engineer", "belfry")
              if view.work.HasField(name)]
    places.append(("mill", pb.Point(x=MILL[0], y=MILL[1])))
    at = view.watch.position
    name, point = min(places, key=lambda place: distance(at, place[1]))
    return name if distance(at, point) <= 80 else ""


def _location_names(clause, names):
    found = set()
    for match in _LOCATION.finditer(clause):
        word = match["first"]
        if word in _NON_LOCATION or word in names:
            continue
        place = next((name for name, token in _PLACE_WORDS.items() if re.fullmatch(token, word)), None)
        if place:
            found.add(place)
        else:
            return None
    return found


def _patient(clause, aliases, address):
    if re.search(r"\b(?:тебя|тебе|вас|вам)\b", clause):
        return address
    if re.search(r"\b(?:себя|себе|свою рану)\b", clause):
        return 0
    # Keep the patient bound to the verb, not to a listener in a name prefix.
    verb = _HEALING.search(clause)
    tail = clause[verb.end():]
    hits = ((match.start(), -len(name), ref) for name, ref in aliases.items() if ref
            and (match := re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", tail)))
    return min(hits, default=(0, 0, 0))[2]


def line_matches_observations(text, book, *, planning, address, inventory):
    """Check concrete claims separately from questions and opinions."""
    aliases = {**book.lexicon.accusative, **book.lexicon.names}
    for name, ref in book.lexicon.names.items():
        first = name.split(" · ")[0]
        if ref and re.fullmatch(r"[а-я]+", first):
            indirect = ("льву" if first == "лев" else first[:-1] + "е" if first.endswith("а")
                        else first[:-1] + "е" if first.endswith("я") else first + "у")
            aliases.setdefault(indirect, ref)
    names = {name.split(" · ")[0] for name in aliases}
    names.update(name.split()[0] for name in aliases)
    if planning and (_TIME.search(text) or _UNKNOWN_GEAR.search(text)):
        return False
    for clause in re.findall(r"[^.!?]+[.!?]*", text):
        question = clause.endswith("?")
        if planning or re.search(r"\b(?:был\w*|выш\w*|выскоч\w*|видел\w*|заметил\w*|"
                                 r"ранил\w*|напал\w*|появил\w*|преврат\w*|перевяз\w*|"
                                 r"направ\w*|подош\w*|бежал\w*|где|откуда)\b", clause):
            mentioned = _location_names(clause, names)
            if mentioned is None:
                return False
            if mentioned and not (book.cursed or planning or question):
                # A daylight stop does not establish where a night incident happened.
                observed = {place for _, place in book.sight_places.values()}
                observed.update(place for _, place in book.night_places)
                if not re.search(r"\b(?:ноч\w*|звер\w*|ран\w*|преврат\w*|напад\w*)\b", clause):
                    observed.update(book.stops)
                    if book.stop.place:
                        observed.add(book.stop.place)
                if not mentioned <= observed:
                    return False
        gear = {key for key, token in _GEAR.items() if re.search(r"\b(?:" + token + r")\b", clause)}
        equipment = _EQUIP.search(clause)
        if equipment and not question and not _OPINION_OR_NEGATION.search(clause[:equipment.start()]):
            if _UNKNOWN_GEAR.search(clause) or gear.difference(inventory):
                return False
            if planning and not gear and re.search(r"\bс собой [а-я]", clause) and not re.search(
                    r"\b(?:меня|нас|себя|других|еще кого)\b", clause):
                return False
        healer = _HEALING.search(clause)
        if book.cursed or question or not healer:
            continue
        before = clause[:healer.start()].strip()
        if _OPINION_OR_NEGATION.search(before):
            continue
        if before and not _FIRST_PERSON.search(before):
            # A sentence about someone else's healing is not an admission.
            # A vocative can precede an omitted first-person subject.
            if not before.endswith(","):
                continue
        patient = _patient(clause, aliases, address)
        if re.search(r"\bсеб[яе]\b|\bсвою рану\b", clause):
            if not any(ref == book.me for _, _, ref in book.treatments):
                return False
        elif not patient or not any(ref == patient for _, _, ref in book.treatments):
            return False
    return True
