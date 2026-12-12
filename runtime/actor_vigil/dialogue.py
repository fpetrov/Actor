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
    "invite_kit": ("Разделимся. Сходишь за повязкой?",
                   "До темноты ещё есть время. Запасёшься повязками?"),
    "invite_watch": ("Нам бы узнать, кто берёт руны. Проверишь алтари?",
                     "Присмотришь за рунами, пока светло?"),
    "invite_bell": ("Я за работу. Вечером созовёшь сход?",
                    "Возьму заказ. Ударишь в колокол на закате?"),
    "accept_kit": ("Ладно, зайду в лавку за повязкой.", "За повязкой схожу я. Зови, если что."),
    "accept_watch": ("Договорились. Проверю, кто ходит к алтарям.", "Хорошо, за рунами послежу я."),
    "accept_bell": ("Договорились. К сумеркам буду у звонницы.", "Сход на мне. Встретимся у колокола."),
    "decline": ("Не могу обещать. Успеешь без меня?", "Не рассчитывай на меня, у меня другие планы."),
    "ready": ("Повязка при мне. Увидите раненого — зовите.", "Если кого ранят, зовите меня. Есть повязка."),
    "ask": ("Кто видел, как снимали руну?", "У алтарей кто-нибудь был?"),
    "repeat": ("Не совсем понятно. Скажи проще, пожалуйста.", "Could you put that another way?"),
    "follow_up": ("Как там твой дозор у алтарей?", "Что у алтарей? Удалось за кем-то проследить?"),
    "nothing": ("Не знаю, кто это.", "Мне пока некого назвать."),
    "confirm": ("Это было у меня на глазах. Кто ещё стоял рядом?", "Я это точно помню. Кто подтвердит?"),
    "unidentified": ("При нападении лица было не разобрать.", "Там был зверь. Кто это, не знаю."),
    "veiled": ("Зеркало не показало лица.", "В зеркале не удалось разглядеть лицо."),
    "deny": ("Я не зверь. Кто видел обратное?", "Я такой же житель, как и вы. Откуда подозрения?"),
    "challenge": ("Откуда ты это знаешь? Кто был рядом?", "Кто ещё это видел? Одних слухов мало."),
    "caution": ("Мне не хватает улик. Я пока воздержусь.", "По одному слуху я голосовать не буду."),
    "respond": ("Спешу на помощь. Есть повязка.", "Иду к вам с повязкой."),
    "attend": ("Я займусь раненым. Проверьте, нет ли других.",
               "У меня есть повязка. Этому раненому помогу я."),
    "healed": ("Раненому лучше. Берегите припасы.", "Здесь раненый уже на ногах. Кто ещё ранен?"),
    "stay": ("Подожди, вместе безопаснее.", "Не уходи один. Давай держаться рядом."),
    "along": ("Хорошо, держимся вместе.", "Ладно, я рядом."),
    "request": ("Кто-нибудь, нужна повязка {place}!", "Помогите, раненый {place}!"),
    "summon": ("У тебя осталась повязка? Раненый {place}!", "Нужна твоя помощь {place}! Есть повязка?"),
    "danger": ("Осторожно, зверь {place}!", "Не подходите, чудовище {place}!"),
    "alarm": ("Я ранен! Я {place}!", "Помогите! Я {place}, у меня рана!"),
    "report": ("При мне с алтаря сняли руну. Это {who}.", "Я знаю, кто взял руну. Это {who}."),
    "change": ("Превращение было на моих глазах. Это {who}.", "Я знаю, кто стал зверем. Это {who}."),
    "recognize": ("При нападении мне удалось узнать зверя. Это {who}.", "Знаю, кто на нас напал. Это {who}."),
    "mirror": ("По зеркалу знаю, кто носит метку. Это {who}.", "{who} — в моём зеркале видна метка."),
    "alibi": ("{who} — в моём зеркале обычное отражение.", "По зеркалу знаю, что {who} без метки."),
    "accuse": ("Под подозрением — {who}",),
    "relay": ("Ходит слух, что {who} — зверь. Кто подтвердит?", "Зверь — {who}? Я знаю об этом лишь со слов других."),
    "defend": ("У нас уговор о помощи. {who} под подозрением? Почему?",
               "{who} и я заодно. Есть хоть один свидетель?"),
    "dispute": ("{who}, ты называешь разные имена. Кому верить?",
                "{who}, прежде речь шла о другом человеке. Что изменилось?"),
    "object": ("Не могу согласиться. {who}, откуда такие сведения?",
               "У меня другие сведения. {who}, кто подтвердит твои слова?"),
    "check": ("Кто знает, где сейчас {who}?", "Где сейчас {who}? Кто-нибудь знает?"),
}

# The NPCs use these phrases in FordVillageCouncil.SpeakAtFire. Parse only
# the visible words. A traveller can make an identical claim.
TESTIMONY = (
    ("report", "{who} — я видел руну в руках у алтаря."),
    ("change", "{who} — я видел, как проступили клыки!"),
    ("recognize", "{who} — я узнал этого волка у места нападения."),
)

IDENTIFICATIONS = frozenset(("report", "change", "recognize", "mirror"))
SIGHT_CLAIM = {"sight_rune": "report", "sight_change": "change", "sight_attack": "recognize",
               "sight_marked": "mirror"}


@dataclass(frozen=True, slots=True)
class Statement:
    intent: str
    subject: int = 0
    place: str = ""

    @property
    def first_hand(self):
        return self.intent in IDENTIFICATIONS

    @property
    def request(self):
        return self.intent in ("request", "alarm", "summon")

    @property
    def concern(self):
        return self.first_hand or self.intent in ("accuse", "relay")


def phrase(statement: Statement, names, variation=0):
    variants = SAYINGS[statement.intent]
    form = variants[variation % len(variants)]
    value = form.format(who=names.get(statement.subject, ""), place=LANDMARKS.get(statement.place, "рядом"))
    if "{who}" in form and (not statement.subject or not names.get(statement.subject)):
        raise ValueError("This line needs an unambiguous speaker-visible name")
    return value


def normalize(words):
    return " ".join(words.casefold().replace("ё", "е").split())


class Lexicon(dict):
    def __init__(self, names):
        super().__init__()
        self.names = {}
        for ref, name in names.items():
            key = normalize(name)
            # Prefer silence if case folding or a missing ё merges names.
            self.names[key] = 0 if key in self.names else ref


def vocabulary(names):
    """Build exact matches once per roster. A collision is treated as unknown."""
    words = Lexicon(names)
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


# Allow short human turns while keeping the language closed. A landmark
# is a public name, never coordinates or another player's actual position.
_PLACES = {
    **{label: key for key, label in LANDMARKS.items()},
    "у колокола": "belfry", "возле лавки": "shop", "у магазина": "shop",
    "возле мельницы": "mill", "у торговца": "shop", "возле колокола": "belfry",
    **{f"{at} {article}{label}": key
       for at in ("by", "at", "near") for article in ("", "the ")
       for label, key in (("bell", "belfry"), ("belfry", "belfry"), ("shop", "shop"),
                          ("mill", "mill"), ("engineer", "engineer"))},
}
_ALARM = re.compile(r"(?:я )?ранен[а]?|помогите(?: мне)?|на помощь|help(?: me)?|i am hurt|i'm hurt")
_AID = re.compile(r"нужна (?:помощь|повязка)|здесь раненый|раненый|(?:we |i )?need (?:help|a bandage)")
_WARNING = re.compile(r"(?:осторожно[, !]+)?(?:зверь|монстр|волк|вампир|wolf|beast|monster)(?: рядом)?")
_SHORT = (
    ("ask", re.compile(r"кто (?:снял|взял|забрал) руну|кто был у алтар(?:я|ей)|"
                       r"кто видел (?:зверя|волка|руну)|who took the rune|who saw the (?:wolf|beast)")),
    ("challenge", re.compile(r"кто еще это видел|откуда ты знаешь|how do you know|who else saw it")),
    ("stay", re.compile(r"(?:давай )?(?:пойдем|идем|держимся) вместе|stay with me|let's stick together")),
    ("invite_watch", re.compile(r"проверишь алтар(?:и|ь)|присмотришь за рунами|can you watch the runes")),
    ("invite_kit", re.compile(r"принесешь повязку|сходишь за повязкой|can you bring a bandage")),
    ("invite_bell", re.compile(r"созовешь сход|ударишь в колокол|can you ring the bell")),
)
_NAME = r"(?P<who>[\w-]+(?: [\w-]+){0,3}(?: · [0-9]{1,10})?)"
_SAW = r"я видел[а]?,? как "
_CLAIMS = (
    ("report", re.compile(_SAW + _NAME + r" (?:снял|взял|забрал)а? руну")),
    ("report", re.compile(r"i saw " + _NAME + r" take (?:a|the) rune")),
    ("change", re.compile(_SAW + _NAME + r" (?:превратился|превратилась) в (?:зверя|волка)")),
    ("change", re.compile(r"i saw " + _NAME + r" turn into a (?:beast|wolf)")),
    ("mirror", re.compile(r"зеркало показало[, ]+" + _NAME + r" с меткой")),
    ("mirror", re.compile(r"my mirror showed " + _NAME + r" is marked")),
    ("alibi", re.compile(r"зеркало показало[, ]+" + _NAME + r" без метки")),
    ("alibi", re.compile(r"my mirror cleared " + _NAME)),
    # The speaker names a suspect but does not claim first-hand access.
    ("relay", re.compile(_NAME + r" (?:[—-] )?(?:зверь|волк|вампир|(?:взял|снял)а? руну)")),
    ("relay", re.compile(_NAME + r" (?:is (?:a|the) (?:wolf|beast)|took the rune)")),
)


def split_landmark(short):
    """Match a complete public place suffix. No free coordinates or player names."""
    for label, ref in _PLACES.items():
        if short.endswith(" " + label):
            return short[:-len(label)].rstrip("!., "), ref
    return short, ""


def interpret(words, lexicon):
    if not 1 <= len(words) <= 90 or not printable(words):
        return Statement("unknown")
    key = normalize(words)
    note = lexicon.get(key)
    if note:
        return note
    short = key.rstrip("!?. ")
    for intent, pattern in _SHORT:
        if pattern.fullmatch(short):
            return Statement(intent)
    if "?" in key or {"не", "нет", "not", "no"} & set(key.split()):
        return Statement("unknown")
    for intent, pattern in _CLAIMS:
        match = pattern.fullmatch(short)
        if match:
            subject = getattr(lexicon, "names", {}).get(match["who"], 0)
            return Statement(intent, subject) if subject else Statement("unknown")
    short, place = split_landmark(short)
    if place and short in ("помогите, я", "помогите! я", "help, i'm", "help! i'm"):
        return Statement("alarm", place=place)
    for intent, pattern in (("alarm", _ALARM), ("request", _AID), ("danger", _WARNING)):
        if pattern.fullmatch(short):
            return Statement(intent, place=place)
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
