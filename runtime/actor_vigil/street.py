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
_GROUP = re.compile(r"^(?:ребята?|народ|друзья|слушай(?:те)?|всем привет|привет|кто-нибудь|hey everyone|guys)[,!]? ")
_POLITE = re.compile(r"^(можешь|можете|сможешь|сможете),? пожалуйста,? ")
_VOLUNTEER = re.compile(r"^(?:кто(?:-нибудь)? (?:может|сможет)|кто из вас может) ")
_THIRD = re.compile(r"^кто(?:-нибудь)? (купит|сходит|проверит|созовет|выполнит|возьмет) (.+)$")
_VERBS = {"купит": "купи", "сходит": "сходи", "проверит": "проверь",
          "созовет": "созови", "выполнит": "выполни", "возьмет": "возьми"}
_BRIEF = {
    "stay": re.compile(r"кто (?:пойдет |побежит )?(?:со мной|за мной)|кто-нибудь (?:пойдет )?со мной"
                       r"|(?:го|погнали|побежали|давай(?:те)?) (?:со мной|за мной)"
                       r"|(?:давай(?:те)? )?(?:походим|побегаем) вместе"
                       r"|(?:пойдем|пойдете|пойдешь|го|давай(?:те)?|погнали|побежали) (?:вместе|вдвоем)"
                       r"|(?:можно|можем) (?:пойти |ходить )?вместе|who(?:'s| is) (?:coming )?with me"),
    "ask_work": re.compile(r"(?:а )?(?:ты|вы) куда|куда (?:ты |вы )?(?:собрался|собралась|собрались|"
                           r"направляешься|бежишь|бежите|идем)|(?:а )?что (?:мы )?делаем"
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
    if not note.subject and (note.intent in OFFERS or note.intent in (
            "greeting", "ask_work", "ask_where", "room_opinion")):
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


def _current(view, voices):
    """Read only the owner's bounded receipt tail. Never include raw player-controlled text."""
    from .dialogue import SAYINGS, phrase
    from .neighbours import opportunity
    from .social_memory import Ledger

    w = view.watch
    if (view.phase not in ("day", "night") or w.out or w.wounded or w.changing or w.transformed
            or w.flight_remaining or view.nearby.partial or not w.earshot.recent or not w.earshot.self):
        return None
    try:
        book = Ledger(w, "street-card", memory="direct")
    except ValueError:
        return None
    book.observe(view, 0.)
    nearby = {p.ref: p for p in view.nearby.people if p.addressable and not p.wounded}
    row = opportunity(book, nearby, 0., include_direct=True)
    if (not row or row.mode not in w.earshot.channels or any(
            r.number > row.number and r.speaker == book.me and r.target == row.speaker for r in book.turns)):
        return None
    current = {"receipt": row.number, "sender": row.speaker, "voice": row.mode,
               "request": row.intent, "place": row.note.place, "voiceAvailable": row.mode in voices,
               "ageSeconds": round(-row.when, 2)}
    if row.intent in OFFERS:
        response = Statement(OFFERS[row.intent], place=row.note.place if row.intent == "invite_meet" else "")
        current.update(ifWilling=phrase(response, {}), decline=SAYINGS["decline"][0])
    return current


def card(view, voices):
    return {
        "current": _current(view, voices),
        "examples": {"greeting": "Привет!", "ask_work": "Как дела?", "stay": "Пойдём вместе?",
                     "invite_meet": "Встретимся у лавки?", "invite_order": "Помогите с заказами",
                     "invite_kit": "Купите бинт", "invite_watch": "Проверьте алтари",
                     "invite_bell": "Созовите сход", "part": "Разойдёмся", "ask_where": "Где ты был?"},
        "rules": "Current uses up to six seconds of local hearing. A request is optional. Check safety, "
                 "time, resources and prior promises. To answer use vigil.say with target=sender in the same "
                 "voice. Only aside is private. Check the echo before acting. Use talk or whisper without "
                 "a target to invite volunteers. Wait for a reply. A walk lasts up to 12 s. Check companion. "
                 "A meeting names one public place. The order is your own and the bandage goes into your bag. "
                 "Check cooperation to give a spare. Report only your own visits today if asked where you went. "
                 "A location claim is not proof. Do not assume anyone heard or agreed."}
