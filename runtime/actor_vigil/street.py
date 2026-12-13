"""Short local requests. A spoken name never replaces the game-supplied address."""
from __future__ import annotations

import re

from .actions import printable
from .dialogue import PARTINGS, Statement, normalize, vocabulary
from .handbook import LOCAL_LETTERS
from .neighbours import OFFERS
from .requests import listen

_WORDS = vocabulary({})
_HANDLE = re.compile(r"[\w-]+(?: [\w-]+){0,3}(?: · [0-9]{1,10})?")
_GROUP = re.compile(r"^(?:ребята|народ|друзья|всем привет|привет|кто-нибудь|hey everyone|guys)[,!]? ")
_POLITE = re.compile(r"^(можешь|можете|сможешь|сможете),? пожалуйста,? ")
_VOLUNTEER = re.compile(r"^(?:кто(?:-нибудь)? (?:может|сможет)|кто из вас может) ")
_THIRD = re.compile(r"^кто(?:-нибудь)? (купит|сходит|проверит|созовет|выполнит|возьмет) (.+)$")
_VERBS = {"купит": "купи", "сходит": "сходи", "проверит": "проверь",
          "созовет": "созови", "выполнит": "выполни", "возьмет": "возьми"}
_BRIEF = {
    "stay": re.compile(r"кто (?:пойдет |побежит )?(?:со мной|за мной)|кто-нибудь (?:пойдет )?со мной"
                       r"|(?:пойдем|пойдете|пойдешь|го|давай(?:те)?|погнали|побежали) (?:вместе|вдвоем)"
                       r"|(?:можно|можем) (?:пойти |ходить )?вместе|who(?:'s| is) (?:coming )?with me"),
    "ask_work": re.compile(r"(?:а )?(?:ты|вы) куда|куда (?:собрался|собралась|собрались|направляешься)"
                           r"|что (?:у тебя|у вас) (?:за дело|по плану)|where are you going"),
    "greeting": re.compile(r"есть минутка|можно (?:тебя |вас )?(?:на минутку|спросить)"
                           r"|постой(?:те)?,? (?:минутку|есть разговор)|got a minute"),
}


def _request(text):
    if text in PARTINGS:
        return Statement("part")
    text = _POLITE.sub(r"\1 ", text)
    text = _VOLUNTEER.sub("можешь ", text)
    short = text.rstrip("!?… .")
    for intent, form in _BRIEF.items():
        if form.fullmatch(short):
            return Statement(intent)
    # Third person by itself may be a prediction. Require "кто".
    if match := _THIRD.fullmatch(short):
        text = _VERBS[match[1]] + " " + match[2]
    note = listen(text, _WORDS)
    if not note.subject and (note.intent in OFFERS or note.intent in ("greeting", "ask_work")):
        return note
    return None


def invitation(words, lexicon, target, speaker):
    """Optional (request, vocative) for a whole local turn. No evidence or identity claims."""
    if not 1 <= len(words) <= LOCAL_LETTERS or not printable(words):
        return None
    key = normalize(words)
    if key in lexicon or key in PARTINGS:
        return None
    name, comma, rest = key.partition(",")
    if comma and name in lexicon.names and _HANDLE.fullmatch(name):
        called = lexicon.names[name]
        if note := _request(rest.strip()):
            if not called or called == speaker or target not in (0, called):
                return Statement("unknown"), 0
            return note, called
    body = _GROUP.sub("", key, count=1)
    # Retain the interrogative subject for "Кто-нибудь купит бинт?"
    note = _request(key) or (body != key and _request(body))
    if note and note.intent != "part":
        return note, 0
    return None
