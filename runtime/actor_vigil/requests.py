"""Conservative, whole-turn fallback for social requests, with no claim or identity channel."""
from __future__ import annotations

import re

from .actions import printable
from .dialogue import Statement, interpret, normalize, split_landmark
from .handbook import LOCAL_LETTERS

READINGS = ("literal", "requests")

ACTS = frozenset(("alarm", "request", "danger", "ask", "challenge", "stay",
                  "invite_bell", "invite_watch", "invite_kit"))

# Imperative and interrogative forms only when an action is requested.
# Avoid matching an arbitrary span inside a denial, quotation or report.
_BEAST = r"(?:зверь|волк|вампир|оборотень|чудовище|монстр)"
_WOLF = r"(?:wolf|vampire|monster|werewolf|beast)"
_PLEASE = r"(?:(?:ну|пожалуйста|прошу|поскорее|скорее|быстро|эй)[, ]+)?"
_MAY = r"(?:(?:можешь|сможешь|можете|сможете) )?"
_COULD = r"(?:(?:can|could|will|would) you )?"
_ARM = r"(?:повяз(?:ка|ки|ку|ок|кой|ками)|бинт(?:ы|ов|ом|ами)?)"
_HERE = r"(?:тут|здесь|рядом|у нас)"
_PERSON = r"(?:кто-то|житель|человек|путник|девушка|парень|он|она)"
_BASE = {
    "alarm": (
        r"(?:я )?(?:ранен[а]?|истекаю кровью|теряю кровь|весь в крови|вся в крови)|у меня рана",
        r"меня (?:ранили|поранили|укусили|задели|поцарапали)",
        r"(?:перевяжи(?:те)?|спаси(?:те)?|выручи(?:те)?) меня",
        r"помоги(?:те)? мне(?: остановить кровь)?",
        r"мне (?:нужна|нужны) (?:перевязка|помощь|повязка|бинты)",
        r"i(?:'ve been| am|'m| got) (?:hurt|hit|wounded|injured|bitten|bleeding|losing blood)",
        r"(?:bandage|heal|save) me|patch me up|i need help with my (?:wound|injury)",
    ),
    "request": (
        rf"{_HERE} (?:{_PERSON} ранен[а]?|ранен[а]? {_PERSON}|ранен(?:ый|ая)|пострадавший)",
        r"(?:спаси(?:те)?|помоги(?:те)?|перевяжи(?:те)?) ранен(?:ого|ому|ой|ую)",
        r"(?:нужна повязка|нужен бинт|нужна помощь) (?:для )?(?:ранен|пострадавш)(?:его|ому|ого|ей|ой)",
        r"(?:a villager|someone|somebody|a traveller|one of us)(?: here)? is (?:wounded|hurt|injured|bleeding)",
        r"(?:here is|we have|there is|there's) (?:a wounded|an injured) (?:person|villager|traveller)",
        r"(?:he|she|this man|this woman) needs (?:a bandage|help|medical attention)",
    ),
    "danger": (
        rf"{_BEAST} (?:рядом|близко|поблизости|тут|здесь|идет сюда|нападает|совсем близко|"
        r"(?:прямо )?за (?:нами|тобой|вами|спиной))",
        rf"(?:сзади|берегись|смотрите|осторожно|внимание|бегите|прячьтесь)[, ]+{_BEAST}(?: рядом)?",
        rf"(?:сзади|здесь|рядом|тут) {_BEAST},? (?:осторожно|берегись|беги)",
        rf"(?:(?:a|the) )?{_WOLF}(?: is)? (?:here|nearby|close|close by|coming|(?:right )?behind (?:us|you|me))",
        rf"(?:watch out|look out|beware|run|hide)(?: for)?[, ]+(?:(?:a|the) )?{_WOLF}",
        rf"there(?:'s| is) a {_WOLF} (?:here|nearby|coming|behind (?:you|us))",
    ),
    "ask": (
        r"(?:кто|кто-нибудь|ты|вы) (?:видел[аи]?|заметил[аи]?) (?:зверя|волка|вампира|оборотня|монстра|чудовище)",
        r"(?:(?:(?:кто-нибудь|ты|вы) )?видел[аи]?,? )?кто (?:же )?(?:украл|брал|взял|забрал|снял) (?:эту )?руну",
        r"кого (?:ты |вы )?видел[аи]? у (?:камней|алтаря|алтарей|рун)",
        rf"(?:did you|have you|has anyone|has anybody) (?:see|seen|spot|spotted) (?:a|the) {_WOLF}",
        r"(?:did you see|do you know|anyone know|who saw) who (?:took|stole) (?:the|a) rune",
    ),
    "challenge": (
        r"(?:ну |и |а )?откуда (?:тебе|вам) (?:это )?известно",
        r"(?:и |а )?(?:как|чем) (?:ты |вы )?(?:это )?(?:докажешь|докажете)",
        r"кто (?:еще )?(?:может (?:это )?|это может )подтвердить",
        r"(?:можешь|сможешь|можете) подтвердить (?:это|свои слова)",
        r"(?:can|could) (?:you|anyone|anybody) (?:prove|confirm|verify) (?:it|this|that)",
        r"(?:is there|do you have) (?:any )?(?:proof|evidence)|who told you (?:this|that)",
    ),
    "stay": (
        r"(?:(?:ну|ребята|народ),? )?(?:давай(?:те)? |будем )?(?:будем )?"
        r"(?:(?:вместе|рядом|со мной|вдвоем) (?:ходить|идти|бегать|пойдем|побегаем|держаться)|"
        r"(?:ходить|идти|бегать|побегаем|походим|пошли|идем|пойдем|держаться) (?:вместе|вдвоем|рядом))",
        r"(?:можешь |сможешь )?(?:иди|беги|пошли|пойдем|побежали|пойдешь|ходи|пойти|побудь) "
        r"(?:со мной|за мной|рядом со мной)",
        r"(?:давай )?(?:пошли|идем|пойдем|побудем) (?:со мной|вместе|вдвоем)",
        r"(?:давай|будем) держаться (?:рядом|вместе)|держись (?:поближе|рядом)",
        r"(?:идите|иди|пойдем) за мной|(?:подожди|дождись) меня",
        r"(?:let's|can we|shall we|we should) (?:stay|stick|walk|go|travel) together",
        rf"{_COULD}(?:come|stay|walk) with me|wait (?:up )?for me|follow me",
    ),
    "invite_bell": (
        rf"{_MAY}(?:созови(?:те)?|созвать|созовешь|созовете) (?:сход|собрание)",
        rf"{_MAY}(?:ударить|ударь(?:те)?|ударишь|позвони(?:те)?|позвонить|позвонишь) в колокол",
        r"звони(?:те)? (?:к закату|вечером|на закате)",
        rf"{_COULD}(?:go )?(?:ring|sound) (?:the|our) bell(?: for us| at (?:dusk|sunset))?",
        rf"{_COULD}(?:summon|call) (?:a meeting|the council|the village)",
    ),
    "invite_watch": (
        rf"{_MAY}(?:проверь(?:те)?|проверишь|проверить|осмотри(?:те)?|осмотришь|осмотреть|"
        r"охраняй(?:те)?|стереги(?:те)?|покарауль) (?:все )?(?:руны|руну|камни|алтари|алтарь)",
        r"(?:последи|проследи|присмотри|смотри)(?:те)? за (?:рунами|камнями|алтарем|алтарями)",
        rf"{_COULD}(?:(?:keep |stand )?watch (?:over |at )?|guard |check (?:on )?|patrol )"
        r"(?:the|those|our) (?:runes|stones|altars?|shrines?)",
    ),
    "invite_kit": (
        rf"{_MAY}(?:купи(?:те)?|купить|купишь|принеси(?:те)?|принести|принесешь|возьми|"
        rf"захвати|запасись|запастись|возьмешь|захватишь) (?:нам )?(?:(?:пару|несколько|два|две) )?"
        rf"{_ARM}(?: на (?:ночь|вечер))?",
        rf"{_MAY}(?:сходить|сходи(?:те)?|сходишь|сбегай(?:те)?|сбегать|сбегаешь|зайди(?:те)?|зайти|зайдешь) "
        rf"(?:в лавку )?за {_ARM}",
        rf"{_COULD}(?:go )?(?:buy|bring|fetch|stock up on|get|pick up) (?:us )?"
        r"(?:(?:a|some|a couple of|a few) )?(?:bandages?|dressings?)",
    ),
}


def _build():
    for intent, variants in _BASE.items():
        for variant in variants:
            ru = re.search("[а-я]", variant)
            before = _PLEASE if ru else r"(?:(?:quick|please|hey|hurry)[, ]+)?"
            after = r"(?:,? (?:пожалуйста|ладно|скорее|скорей|помогите))?" if ru else r"(?:,? (?:please|quickly))?"
            yield intent, re.compile(before + "(?:" + variant + ")" + after)


_PATTERNS = tuple(_build())


def expansion(text):
    if not printable(text) or len(text) > LOCAL_LETTERS:
        return None
    key = normalize(text)
    # Questions about casualties or imminent danger are not eyewitness reports.
    prompt = "?" in key
    short = key.rstrip("!?. ")
    for intent, form in _PATTERNS:
        if prompt and intent in ("alarm", "request", "danger"):
            continue
        if form.fullmatch(short):
            return Statement(intent)
    return None


def listen(words, lexicon):
    """Expand unknown requests without overriding roster collisions or testimony."""
    note = interpret(words, lexicon)
    if note.intent != "unknown" or len(words) > LOCAL_LETTERS or not printable(words):
        return note
    key = normalize(words)
    if key in lexicon:
        return note
    extra = expansion(words)
    if extra is not None:
        return extra
    if "?" not in key:
        bare, place = split_landmark(key.rstrip("!. "))
        if place:
            extra = expansion(bare)
            if extra and extra.intent in ("alarm", "request", "danger"):
                return Statement(extra.intent, place=place)
    return note
