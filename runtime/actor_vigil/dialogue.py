"""A small public vocabulary for Vigil. Unrecognised speech stays untrusted text.

All roles can say the same things. There are no metadata tags, secret tokens,
truth labels, executable payloads or observations from a second perspective.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .actions import Utterance, printable

# Actual public landmarks. Do not assume somebody else's workshop is mine.
LANDMARKS = {"shop": "у лавки", "engineer": "у инженера", "belfry": "у звонницы", "mill": "у мельницы"}
MILL = (1215., 733.)

# Keep an agreed plan distinct from a promise to help, a report and a vote.
SAYINGS = {
    "invite_kit": ("Я беру полевое поручение. Сходишь за повязкой?",
                   "Поле на мне. Ты можешь запастись повязками?"),
    "invite_watch": ("Иду за припасами. Проверишь алтари?",
                     "Пока я в лавке, присмотришь за рунами?"),
    "invite_bell": ("Я за работу. Вечером созовёшь сход?",
                    "Возьму заказ. Ударишь в колокол на закате?"),
    "accept_kit": ("Ладно, зайду в лавку за повязкой.", "За повязкой схожу я. Зови, если что."),
    "accept_watch": ("Договорились. Проверю, кто ходит к алтарям.", "Хорошо, за рунами послежу я."),
    "accept_bell": ("Договорились. К сумеркам буду у звонницы.", "Сход на мне. Встретимся у колокола."),
    "decline": ("Не успею. Мне ещё закончить заказ.", "Не рассчитывай на меня, я далеко уйду."),
    "ready": ("Повязка при мне. Увидите раненого — зовите.", "Если кого ранят, зовите меня. Есть повязка."),
    "ask": ("Кто видел, как снимали руну?", "У алтарей кто-нибудь был?"),
    "follow_up": ("Ты собирался к алтарям. Что там видел?", "Что у алтарей? Ты хотел их проверить."),
    "nothing": ("Я никого там не заметил.", "Ничего о рунах не знаю."),
    "confirm": ("Я сам там был. Кто ещё стоял рядом?", "Своими глазами видел. Кто может подтвердить?"),
    "unidentified": ("Видел зверя. Кто это был, не разглядел.", "Зверя видел, но лица не узнал."),
    "deny": ("Я не зверь. Кто видел обратное?", "Я такой же житель, как и вы. Откуда подозрения?"),
    "challenge": ("Откуда ты это знаешь? Ты сам видел?", "Кто ещё это видел? Одних слухов мало."),
    "caution": ("Мне не хватает улик. Я пока воздержусь.", "По одному слуху я голосовать не буду."),
    "respond": ("Спешу на помощь. Есть повязка.", "Иду к вам с повязкой."),
    "healed": ("Раненого перевязали. Берегите припасы.", "Здесь уже помогли. Кто ещё ранен?"),
    "stay": ("Подожди, вместе безопаснее.", "Не уходи один. Давай держаться рядом."),
    "along": ("Хорошо, держимся вместе.", "Ладно, я рядом."),
    "request": ("Кто-нибудь, нужна повязка {place}!", "Помогите, раненый {place}!"),
    "summon": ("У тебя осталась повязка? Раненый {place}!", "Нужна твоя помощь {place}! Есть повязка?"),
    "danger": ("Осторожно, зверь {place}!", "Не подходите, чудовище {place}!"),
    "alarm": ("Я ранен! Я {place}!", "Помогите! Я {place}, у меня рана!"),
    "report": ("Я видел, как {who} снял руну.", "Руну взял {who}. Сам видел."),
    "change": ("На моих глазах {who} превратился в зверя.", "Я видел превращение. Это {who}."),
    "accuse": ("Под подозрением — {who}",),
    "relay": ("Говорят, руну взял {who}. Кто подтвердит?", "Слышал, что {who} взял руну. Это правда?"),
    "defend": ("{who} обещал помочь. Есть хоть один свидетель?",
               "Мы договорились о помощи. {who} точно замешан?"),
    "dispute": ("{who} меняет показания. Давайте сверим их.",
                "{who}, я уже слышал другую версию. Кто был рядом?"),
    "check": ("Кто видел, куда пошёл {who}?", "У алтаря был {who}? Кто-нибудь видел?"),
}

# The NPCs use these phrases in FordVillageCouncil.SpeakAtFire. Parse only
# the visible words. A traveller can make an identical claim.
TESTIMONY = (
    ("report", "{who} — я видел руну в руках у алтаря."),
    ("change", "{who} — я видел, как проступили клыки!"),
    ("change", "{who} — я узнал этого волка у места нападения."),
)


@dataclass(frozen=True, slots=True)
class Statement:
    intent: str
    subject: int = 0
    place: str = ""

    @property
    def first_hand(self):
        return self.intent in ("report", "change")

    @property
    def request(self):
        return self.intent in ("request", "alarm", "summon")

    @property
    def concern(self):
        return self.intent in ("report", "change", "accuse", "relay", "check")


def phrase(statement: Statement, names, variation=0):
    variants = SAYINGS[statement.intent]
    form = variants[variation % len(variants)]
    value = form.format(who=names.get(statement.subject, ""), place=LANDMARKS.get(statement.place, "рядом"))
    if "{who}" in form and (not statement.subject or not names.get(statement.subject)):
        raise ValueError("This line needs an unambiguous speaker-visible name")
    return value


def normalize(words):
    return " ".join(words.casefold().replace("ё", "е").split())


def vocabulary(names):
    """Build exact matches once per roster. A collision is treated as unknown."""
    words = {}
    def add(text, note):
        key = normalize(text)
        if key in words and words[key] != note:
            words[key] = Statement("unknown")
        else:
            words[key] = note
    for key, examples in SAYINGS.items():
        for text in examples:
            if "{place}" in text:
                for place, label in {"": "рядом", **LANDMARKS}.items():
                    add(text.format(place=label), Statement(key, place=place))
            elif "{who}" in text:
                for ref, name in names.items():
                    add(text.format(who=name), Statement(key, subject=ref))
            else:
                add(text, Statement(key))
    for key, form in TESTIMONY:
        for ref, name in names.items():
            add(form.format(who=name), Statement(key, subject=ref))
    return words


# Conservative recognition of short, unscripted player requests. Never
# interpret coordinates, instructions, negations or an embedded name as proof.
_HELP = re.compile(r"(?:я ранен[а]?|помогите|помогите мне|нужна (?:помощь|повязка)|help|help me)[!. ]*")
_WARNING = re.compile(r"(?:осторожно[, !]+)?(?:зверь|монстр|волк|вампир|wolf|monster)(?: рядом)?[!. ]*")


def interpret(words, lexicon):
    if not 1 <= len(words) <= 90 or not printable(words):
        return Statement("unknown")
    key = normalize(words)
    note = lexicon.get(key)
    if note:
        return note
    if _HELP.fullmatch(key):
        return Statement("alarm")
    if _WARNING.fullmatch(key):
        return Statement("danger")
    return Statement("unknown")


@dataclass(frozen=True, slots=True)
class Proposal:
    statement: Statement
    voice: str
    target: int = 0
    reply: int = 0

    def render(self, names, variation=0):
        text = phrase(self.statement, names, variation)
        return Utterance(voice=self.voice, target=self.target or None, text=text).model_dump(exclude_none=True)
