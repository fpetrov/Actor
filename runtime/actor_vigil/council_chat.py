"""Respond to delivered council speech and raise questions from one player's evidence."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re

from .actions import printable
from .dialogue import LANDMARKS, SIGHT_CLAIM, normalize, phrase, Statement
from .handbook import MEETING_LETTERS
from .social_memory import Receipt


_INVITATIONS = {"ask", "ask_where", "ask_basis", "ask_opinion", "ask_company", "ask_confirm",
                "open_floor", "room_opinion", "break_silence", "challenge"}
_LEAD_IN = re.compile(r"^(?:(?:ребята|народ|все|коллеги|ну|а|и|так|тогда|в итоге)[, ]+)+")
_OPEN = re.compile(r"^(?:кто|кому|где вы|где кто|что вы|что кто|вы кого|кого|на кого|кто-нибудь|"
                   r"расскажите|скажите|подскажите|может кто|видел ли кто|есть ли у кого|"
                   r"как думаете|что думаете|что скажете|у кого|есть у кого|подозреваете ли)\b")
_OPINION = re.compile(r"^(?:кто|кого|на кого|у кого)\b(?!-)[^.!?,]{0,44}\b(?:подозр\w*|греш\w*)\b")
_AGENDA = re.compile(r"^(?:(?:у (?:вас|нас) )?есть (?:ли )?|какие (?:еще |у вас |у нас )?)(?:еще )?(?:версии|подозрения)\b|"
                     r"^(?:за кого|кого|как) (?:мы |вы |будем )?голосу\w*\b")
_VOTE_TOPIC = re.compile(r"\b(?:версии|подозр\w*|голосу\w*)\b|\bкого счита\w* (?:вампиром|монстром)\b")
_VOTE_ANSWER = re.compile(r"\b(?:верс\w*|улик\w*|подозр\w*|голос\w*|имен\w*|имя|кандидат\w*|"
                          r"доказательств\w*|никого|свидетел\w*|сомнева\w*|не определил\w*)\b")
_PROMPT = re.compile(r"^(?:подтверди(?:те)?|объясни(?:те)?|расскажи(?:те)?|"
                     r"скажи(?:те)?|подскажи(?:те)?|уточни(?:те)?|назови(?:те)?)\b")
_PLAIN_QUESTION = re.compile(r"^(?:кто где (?:был\w*|ходил\w*)|кто (?:видел\w*|слышал\w*)|"
                             r"где (?:ты|вы) был\w*|как (?:ты думаешь|думаете))\b")
_NAMED_QUESTION = re.compile(r"^(?:(?:ты|вы) (?:кого|что|где|когда|почему|зачем|с кем|можешь|можете|"
                             r"(?:сам[аи]? )?(?:видел\w*|слышал\w*|подозрева\w*))|"
                             r"(?:ты|вы) с [^.!?]{1,45}\b(?:был\w*|встретил\w*|пересек\w*)|"
                             r"(?:можешь|можете|что|где|когда|почему|зачем|с кем|знаешь ли))\b")
_WHERE = re.compile(r"\b(?:кто где|где кто|где (?:(?:вы|ты) )?(?:был[аи]?|находил\w*)|"
                    r"чем (?:ты|вы) занимал\w*|что (?:ты|вы) делал\w*)\b")
_HEAL = re.compile(r"\b(?:лечил\w*|вылеч\w*|исцел\w*|перевяз\w*|повязк\w*|спасл\w*)\b")
_SIGHTING = re.compile(r"\b(?:мелькнул\w*|силуэт\w*|разглядел\w*|заметил\w*|"
                      r"видел[аи]?|слышал[аи]?)\b")
_SHADOW = re.compile(r"\b(?:тень|силуэт\w*|мелькнул\w*)\b")
_ROUTE = re.compile(r"\b(?:до звона|я|меня|был[аи]?|заходил[аи]?|прошел|заглядывал[аи]?)\b")
_COMPANY = re.compile(r"\b(?:пересек\w*|встретил\w*|были вместе|с [\w-]+ (?:ночью |днем )?был\w*)\b")
_SPEAK_GAP = .85
_TURNS = {
    "answer": "Ответь на вопрос с учётом того, что уже ответили другие.",
    "opening": "Задай один короткий вопрос игроку, с которым ты действительно пересёкся.",
    "defence": "Ответь на слова обвинителя, опираясь на свою версию событий.",
    "follow": "Уточни конкретное показание. Спроси про время, место или свидетеля.",
    "reaction": "Продолжи мысль собеседника, если можешь добавить деталь или уточнение.",
}


def _clause_audience(words, names):
    # Bound an address to a vocative. A name later in the question can be
    # its subject, and a name in a statement need not be its audience.
    text = _LEAD_IN.sub("", normalize(words))
    parts = re.split(r"\s*[,:—]\s*", text)
    recipients, consumed = [], 0
    for part in parts[:-1]:
        handles = [names.get(name, 0) for name in re.split(r"\s+и\s+", part)]
        if not all(handles):
            break
        recipients.extend(handles)
        consumed += 1
    body = _LEAD_IN.sub("", ", ".join(parts[consumed:])) if recipients else text
    if not recipients:
        for name, ref in sorted(names.items(), key=lambda item: -len(item[0])):
            if text.startswith(name + " "):
                rest = _LEAD_IN.sub("", text[len(name) + 1:])
                if (_OPEN.match(rest) or _PROMPT.match(rest) or _NAMED_QUESTION.match(rest)
                        or "?" in rest and re.match(r"^(?:ты|вы)\b", rest)):
                    recipients, body = [ref], rest
                break
    plain = _OPINION.match(body) or _AGENDA.match(body) or _PROMPT.match(body) or _PLAIN_QUESTION.match(body)
    if recipients and ("?" in body or plain or _NAMED_QUESTION.match(body)):
        return tuple(dict.fromkeys(recipients))
    if plain or "?" in body and _OPEN.match(body):
        return None
    return ()


def question(row, names):
    """Return named recipients or None for an explicit question to the room."""
    exact = {normalize(name): ref for ref, name in names.items()}
    # A preceding account may be followed by another sentence with a question.
    clauses = re.findall(r"[^.!?]+[.!?]*", row.words)
    for clause in clauses or [row.words]:
        audience = _clause_audience(clause, exact)
        if audience != ():
            return audience
    if row.intent in _INVITATIONS:
        return (row.subject,) if row.subject else None
    return ()


@dataclass(frozen=True)
class Line:
    text: str
    topic: str
    reply: int = 0


@dataclass(frozen=True)
class Pending:
    focus: Receipt | None
    fallback: Line | None
    task: asyncio.Task
    expires: float
    cursor: int
    reply: bool


class CouncilChat:
    def __init__(self, book, model):
        self.book = book
        self.model = model
        self.day = None
        self.pending = None
        self.sending = None
        self.used = set()
        self.requests = 0
        self.voluntary = 0
        self.cover = ""

    def close(self):
        if self.pending:
            self.pending.task.cancel()
            self.pending = None
        self.sending = None

    def _facts(self):
        b = self.book
        facts = [self._where(activity=True)]
        facts += [f"Я перевязал раны {b.names[ref]}." for _, _, ref in sorted(b.treatments) if ref in b.names]
        for _, phase, ref in sorted(b.encounters)[-9:]:
            facts.append(f"Встречал {b.names[ref]} {'ночью' if phase == 'night' else 'днём'}.")
        for ref, kind in b.direct.items():
            if ref in b.names and kind in SIGHT_CLAIM:
                facts.append(phrase(Statement(SIGHT_CLAIM[kind], ref), b.names))
        return facts

    def _where(self, *, activity=False):
        b = self.book
        earlier = next((place for place in reversed(b.stops) if place != "belfry"), "")
        place = (earlier if activity else "") or b.stop.place
        if place:
            location = LANDMARKS[place]
            routes = (f"Заглядывал {location}.", f"До звона — {location}.",
                      f"Меня можно было встретить {location}.")
            words = routes[b.me % len(routes)] if activity else phrase(Statement("last_stop", place=place), b.names)
        else:
            words = "Последнее место перед звоном точно не назову."
        if activity and b.order_progress:
            task = f"Закончил «{b.completed_title}»." if b.completed_title else b.order_progress
            if self._valid(words + " " + task):
                return words + " " + task
        return words

    def _cover(self):
        if not self.cover:
            # A public alibi should survive a second question. Use the
            # traveller's real pre-bell stop as cover for the hidden activity.
            self.cover = self._where() if self.book.stop.place else "До звона шёл один по своим делам."
        return self.cover

    def _answer(self, row, recipients, floor, seated):
        b = self.book
        text = normalize(row.words)
        if _HEAL.search(text) and recipients and b.me in recipients:
            patients = {ref for _, _, ref in b.treatments}
            speaker = b.names[row.speaker]
            if row.speaker in patients and re.search(r"\b(?:меня|мне)\b", text):
                return f"{speaker}, да, я перевязал тебе рану."
            named_patient = next((ref for ref in patients if ref != b.me and ref in b.names
                                  and re.search(r"\b" + re.escape(normalize(b.names[ref])) + r"\b", text)), None)
            if named_patient:
                return f"Да, я перевязал рану. Это был игрок {b.names[named_patient]}."
            return f"{speaker}, я такого лечения подтвердить не могу."
        if re.search(r"\b(?:сам видел|сама видела|своими глазами|лично видел\w*|от кого-то|откуда знаешь)\b", text):
            last = next((r for r in reversed(floor) if r.number < row.number and r.speaker == b.me
                         and r.note.first_hand), None)
            if last and SIGHT_CLAIM.get(b.direct.get(last.subject)) == last.intent:
                return "Это я видел сам. Могу поручиться только за этот момент."
            if last and b.cursed:
                return "Я говорю о том моменте, который только что описал."
            return "Своими глазами этого не видел. Могу только сверить, кто что сказал."
        stance = _LEAD_IN.sub("", text)
        if recipients:
            stance = stance.split(",", 1)[-1].strip()
        if row.intent == "ask_where" or _WHERE.search(text):
            return self._cover() if b.cursed else self._where(activity=True)
        if not b.cursed and (row.intent == "ask_opinion" or _OPINION.match(stance) or _AGENDA.match(stance)
                             or recipients and re.search(r"\b(?:кого|на кого)\b.*\bподозрева\w*", text)):
            for ref, kind in b.direct.items():
                if ref in seated and ref not in b.cleared and kind in SIGHT_CLAIM:
                    return phrase(Statement(SIGHT_CLAIM[kind], ref), b.names)
            account = next((r for r in reversed(floor) if r.number < row.number and r.note.first_hand
                            and r.subject in seated - {b.me} and r.subject not in b.cleared), None)
            if account:
                return f"Прозвучало имя «{b.names[account.subject]}». Хочу сверить показания."
        if b.cursed and re.search(r"\b(?:алиби|твою версию|твои слова)\b", text):
            return self._cover()
        if recipients and re.search(r"\bкогда мы (?:встретил\w*|пересек\w*)\b", text):
            if any(day == b.day and ref == row.speaker for day, _, ref in b.encounters):
                return "Да, мы пересеклись. Больше никого не помню."
            return "Я не помню этой встречи. Кто ещё там был, сказать не могу."
        if row.intent == "ask_company" or recipients and _COMPANY.search(text):
            peer = getattr(row.note, "peer", 0) or next((ref for ref in recipients or () if ref != b.me), 0)
            if not peer:
                peer = next((ref for ref in b.others if re.search(
                    r"\bс " + re.escape(normalize(b.names[ref])) + r"(?:ом|ем|ой)?\b", text)), 0)
            if not peer:
                return "О ком ты спрашиваешь?"
            periods = {phase for day, phase, ref in b.encounters if ref == peer and day >= b.day - 1}
            preferred = "night" if getattr(row.note, "period", "") == "night" or "ночью" in text else "day"
            if preferred in periods:
                return ("Ночью" if preferred == "night" else "Днём") + " пересекались. За всё время не поручусь."
            if periods:
                return "Мы пересекались в другое время. За этот отрезок не поручусь."
            return "Я такой встречи не помню. Его маршрут подтвердить не могу."
        return ""

    def _fallback(self, row):
        text = normalize(row.words)
        if "алиби" in text or row.intent == "ask_confirm":
            return "Я не могу подтвердить, что они были вместе."
        if row.intent == "ask_basis":
            return "Я бы сначала проверил, кто это видел сам."
        if _VOTE_TOPIC.search(text):
            cautious = ("Пока рано голосовать по одной догадке.",
                        "У меня пока нет имени. Хочу сверить маршруты.",
                        "Я бы пока пропустил. У нас мало улик.",
                        "Я слышал версии, но веских причин голосовать пока нет.",
                        "Я ещё не определился. Где можно проверить эту версию?")
            return cautious[self.book.me % len(cautious)]
        return "По этому вопросу у меня нет надёжных наблюдений."

    def _options(self, floor, seated, now, elapsed):
        b = self.book
        peers = seated - {b.me}
        if not peers or self.voluntary >= 4:
            return []
        claims = [r for r in floor if r.speaker in peers]
        rank = sorted(seated).index(b.me)
        if elapsed < 4.5 + .55 * rank or floor and now - floor[-1].when < 1.8 + .33 * rank:
            return []
        result = []
        if "report" not in self.used and not b.cursed:
            for ref, kind in b.direct.items():
                if ref in peers and kind in SIGHT_CLAIM:
                    result.append(Line(phrase(Statement(SIGHT_CLAIM[kind], ref), b.names), "report"))
                    break
        if not floor and "opening" not in self.used and elapsed >= 8 + 1.6 * rank:
            contacts = {ref for day, _, ref in b.encounters if day == b.day} & peers
            if contacts:
                name = b.names[min(contacts)]
                result.append(Line(f"{name}, кто ещё был рядом, когда мы встретились?", "opening"))
        for point in reversed(claims):
            key = ("follow", point.number)
            if key in self.used or question(point, b.names) != ():
                continue
            author = b.names[point.speaker]
            text = normalize(point.words)
            if point.note.concern and point.subject == b.me:
                if "defence" not in self.used:
                    account = self._cover() if b.cursed else self._where()
                    words = f"{account} {author}, где ты меня видел?"
                    result.insert(0, Line(words, "defence", point.number))
                result.append(Line(f"{author}, ты сам видел руну у меня? Где?", "follow", point.number))
                break
            # Give participants a deterministic order from the public roster.
            # Several seats can consider the same claim, but one question is enough.
            order = sorted(seated - {point.speaker}, key=lambda ref: (ref < point.speaker, ref))
            if now - point.when < 1.6 + 1.35 * order.index(b.me):
                continue
            if any(r.number > point.number and point.speaker in (question(r, b.names) or ())
                   for r in claims):
                continue
            if point.note.concern and point.subject in peers and point.subject != point.speaker:
                result.append(Line(f"{author}, ты видел это сам или услышал от кого-то?", "follow", point.number))
            elif point.intent == "last_stop" or re.search(r"\b(?:был[аи]?|заходил[аи]?|проходил[аи]?)\b", text):
                result.append(Line(f"{author}, кто может подтвердить твою версию?", "follow", point.number))
            elif _HEAL.search(text):
                result.append(Line(f"{author}, кто был рядом, когда это случилось?", "follow", point.number))
            if len(result) >= 3:
                break
        public = {normalize(r.words) for r in floor}
        return [line for line in result if self._valid(line.text) and normalize(line.text) not in public
                and (line.topic == "follow" or line.topic not in self.used)][:3]

    def _start(self, floor, focus, fallback, left, now, *, reply, seated, known=""):
        model = self.model
        if not model or model.failed or self.requests >= 14 or left < 2.2:
            return False
        b = self.book
        intent = fallback.topic if fallback else "reaction"
        context = {"имя": b.names[b.me], "роль": "вампир" if b.cursed else "мирный житель",
                   "задача": _TURNS[intent], "участники": [b.names[ref] for ref in sorted(seated)],
                   "личная память": self._facts(), "публичный разговор": [
                       [b.names[row.speaker], row.words] for row in floor[-7:]]}
        if focus:
            context["вопрос" if reply else "реплика"] = [b.names[focus.speaker], focus.words]
        if b.cursed and self.cover:
            context["твоя версия"] = self.cover
        if known or intent in ("opening", "defence"):
            context["проверенный контекст"] = known or fallback.text
        loop = asyncio.get_running_loop()
        budget = min(getattr(model, "budget", 3.3), left - .65)
        self.requests += 1
        task = loop.create_task(model.ask(context, loop.time() + budget))
        self.pending = Pending(focus, fallback, task, now + budget, floor[-1].number if floor else 0, reply)
        return True

    @staticmethod
    def _valid(text):
        return bool(text and len(text) <= MEETING_LETTERS and printable(text) and "\n" not in text)

    def _uses_known_names(self, words):
        b = self.book
        forms = " ".join((*b.lexicon.accusative, *b.lexicon.names, b.completed_title, *LANDMARKS.values()))
        known = set(re.findall(r"[а-яёa-z]+", normalize(forms)))
        stems = {name.rstrip("аяйьо") for name in known if len(name) > 2}
        for token in re.finditer(r"\b[А-ЯЁ][а-яё]+\b", words):
            before = words[:token.start()].rstrip()
            after = words[token.end():].lstrip()
            sentence_start = not before or before.endswith((".", "?", "!"))
            if sentence_start and not re.match(r"^(?:,|был\w*\b|сказал\w*\b|в форме\b)", after):
                continue
            name = normalize(token.group())
            if name not in known and not any(name == stem + ending for stem in stems - {""}
                                             for ending in ("у", "ом", "ой", "е", "а", "ы", "и", "ь")):
                return False
        return True

    def _plausible_reply(self, text, request):
        b = self.book
        focus, fallback = request.focus, request.fallback
        if focus and fallback and request.reply and (focus.intent == "ask_where" or _WHERE.search(normalize(focus.words))):
            landmarks = ("лавк", "инженер", "звонниц", "мельниц")
            known = next((name for name in landmarks if name in normalize(fallback.text)), None)
            if known and known not in text:
                return False
        if focus and request.reply and _VOTE_TOPIC.search(normalize(focus.words)) and not _VOTE_ANSWER.search(text):
            if not any(ref in b.others and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text)
                       for name, ref in b.lexicon.accusative.items()):
                return False
        claims_sight = re.search(r"(?:^|\bя )(?:(?:сам[а]?|лично) )?(?:видел[аи]?|заметил[аи]?)\b", text)
        if b.cursed or not claims_sight:
            return True
        if re.search(r"\b(?:тень|силуэт\w*)\b", text):
            return any(row.mode in ("sight_beast", "sight_veiled") and row.day == b.day for row in b.turns)
        return bool(b.direct or b.encounters)

    def _answering(self, floor, seated, now):
        b = self.book
        group = None
        for row in floor:
            if row.speaker == b.me or row.number in b.replied:
                continue
            audience = question(row, b.names)
            if audience == () or audience and b.me not in audience:
                continue
            peers = sorted((seated - {row.speaker}) if audience is None else seated.intersection(audience))
            if now - row.when >= .25 + .34 * peers.index(b.me):
                if audience:
                    return row, audience
                if group is None:
                    group = row
        return group, None

    def _clarify_sighting(self, row):
        if _SIGHTING.search(normalize(row.words)):
            text = f"{self.book.names[row.speaker]}, что именно удалось разглядеть?"
            return Line(text, "reaction", row.number)

    def _review(self, floor, seated, now, left):
        if not floor or self.voluntary >= 4:
            return
        b, row = self.book, floor[-1]
        key = ("review", row.number)
        if row.speaker == b.me or key in self.used or row.words.endswith("?") or question(row, b.names) != ():
            return
        # A fresh, unclassified turn gets one listener initially. Give the
        # next listener a chance if the first has nothing to contribute.
        listeners = sorted(seated - {row.speaker}, key=lambda ref: (ref < row.speaker, ref))
        rank = listeners.index(b.me)
        delay = 1.95 + 1.8 * rank
        if rank < 2 and delay <= now - row.when < delay + 1.5:
            self.used.add(key)
            if not self._start(floor, row, None, left, now, reply=False, seated=seated):
                return self._clarify_sighting(row)

    def _continue_thread(self, floor, seated, now):
        if not floor or now - floor[-1].when < 4.5 + .85 * sorted(seated).index(self.book.me):
            return None
        b = self.book
        routes = {}
        for point in reversed(floor):
            if now - point.when > 45:
                break
            if (point.speaker not in seated - {b.me} or ("follow", point.number) in self.used
                    or question(point, b.names) != ()):
                continue
            if any(point.speaker in (question(row, b.names) or ())
                   for row in floor if row.number > point.number):
                continue
            text = normalize(point.words)
            if _SHADOW.search(text):
                return self._clarify_sighting(point)
            if not (point.intent == "last_stop" or _ROUTE.search(text)):
                continue
            place = next((name for name in LANDMARKS.values() if name in text), "")
            if not place:
                continue
            other = routes.setdefault(place, point)
            if other.speaker != point.speaker:
                names = b.names[point.speaker], b.names[other.speaker]
                words = f"{names[0]} и {names[1]}, вы пересеклись {place}?"
                if self._valid(words):
                    return Line(words, "crosscheck", other.number)

    def _investigate(self, floor, seated, now, elapsed):
        b = self.book
        rank = sorted(seated).index(b.me)
        if (len(seated) < 2 or "investigate" in self.used or elapsed < 20 + 1.8 * rank
                or floor and now - floor[-1].when < 11 + rank):
            return None
        if any("видел кого-нибудь" in normalize(row.words) for row in floor):
            return None
        place = next((p for p in reversed(b.stops) if p in LANDMARKS and p != "belfry"), b.stop.place)
        if place not in LANDMARKS:
            return None
        peers = sorted(seated - {b.me})
        name = b.names[peers[(rank + b.day) % len(peers)]]
        words = f"{name}, ты видел кого-нибудь {LANDMARKS[place]} перед звоном?"
        if self._valid(words):
            return Line(words, "investigate")

    def turn(self, view, now):
        b = self.book
        if self.day != b.day:
            self.close()
            self.day = b.day
            self.used.clear()
            self.requests = self.voluntary = 0
            self.cover = ""
        seated = {s.person_ref for s in view.council.seats if s.person_ref in b.names}
        if b.me not in seated:
            return None
        floor = [r for r in b.turns if r.day == b.day and r.mode == "council" and not r.target
                 and r.speaker in b.names and r.words]
        if self.sending:
            line, cursor, sent_at = self.sending
            if any(r.speaker == b.me and r.number > cursor and r.words == line.text for r in floor):
                if line.topic == "answer":
                    b.replied.add(line.reply)
                else:
                    self.used.add(("follow", line.reply))
                    self.used.add(line.topic)
                    self.voluntary += 1
                self.sending = None
            elif now - sent_at < 2.2:
                return None
            else:
                self.sending = None
        left = view.watch.phase_seconds_left
        if left <= .24 or now - b.last_send < _SPEAK_GAP:
            return None
        row, audience = self._answering(floor, seated, now)
        if self.pending:
            request = self.pending
            focus, fallback, task = request.focus, request.fallback, request.task
            addressed_overtakes_group = request.reply and audience and row != focus and question(focus, b.names) is None
            if (addressed_overtakes_group or not request.reply and (row or floor and floor[-1].number > request.cursor)):
                task.cancel()
                self.pending = None
            elif task.done() or now >= request.expires or left <= .65:
                self.pending = None
                if not task.done():
                    task.cancel()
                    words = ""
                else:
                    words = "" if task.cancelled() else task.result().strip().strip('«»"')
                normalized = normalize(words).strip("!?.")
                repeated = any(normalize(r.words).strip("!?.") == normalized for r in floor)
                attributed = any(words.lower().startswith(name.lower() + ":") for name in b.names.values())
                own_name = normalize(b.names[b.me])
                wrong_speaker = bool(re.search(r"(?<!\w)" + re.escape(own_name) + r"(?!\w)", normalized))
                exposed_role = b.cursed and re.search(r"\bя (?:вампир|монстр|оборотень)\b", normalized)
                generic = normalized.startswith(("по этому вопросу", "у меня нет надежных наблюдений",
                                                 "давайте обсудим", "пока не могу сказать"))
                valid = (self._valid(words) and not repeated and not attributed and not wrong_speaker
                         and not exposed_role and not generic
                         and not normalized.startswith("пропус") and re.search(r"[а-яА-ЯёЁ]{2}", words)
                         and self._uses_known_names(words) and self._plausible_reply(normalized, request))
                if not request.reply:
                    if fallback and fallback.topic == "opening":
                        addressee = normalize(fallback.text.partition(",")[0])
                        valid = (valid and words.endswith("?") and normalized.startswith(addressee + ",")
                                 and len(re.findall(r"[.!?]", words)) == 1)
                    if focus and not fallback and _SHADOW.search(normalize(focus.words)):
                        valid = valid and words.endswith("?") and len(re.findall(r"[.!?]", words)) == 1
                    if valid:
                        return Line(words, fallback.topic if fallback else "reaction",
                                    fallback.reply if fallback else focus.number)
                    if fallback and not any(normalize(r.words) == normalize(fallback.text) for r in floor):
                        return fallback
                    return self._clarify_sighting(focus) if focus and not fallback else None
                if valid and (not words.endswith("?") or re.search(r"[.!]\s+\S", words)):
                    if words.endswith("?"):
                        names = {normalize(name): ref for ref, name in b.names.items()}
                        sentences = re.findall(r"[^.!?]+[.!?]*", words)
                        if _clause_audience(sentences[-1], names) is None:
                            words = "".join(sentences[:-1]).strip()
                    return Line(words, "answer", focus.number)
                return fallback
            else:
                return None
        if row:
            known = self._answer(row, audience, floor, seated)
            fallback = Line(known if self._valid(known) else self._fallback(row), "answer", row.number)
            if known and audience and (_HEAL.search(normalize(row.words)) or _COMPANY.search(normalize(row.words))):
                return fallback
            if self._start(floor, row, fallback, left, now, reply=True, seated=seated, known=known):
                return None
            return fallback
        if left < 5:
            return None
        elapsed = view.discussion_seconds - left
        reaction = self._review(floor, seated, now, left)
        if reaction or self.pending:
            return reaction
        continuation = self._continue_thread(floor, seated, now)
        if continuation:
            return continuation
        options = self._options(floor, seated, now, elapsed)
        if options:
            fallback = options[0]
            if fallback.topic == "report":
                return fallback
            focus = next((r for r in floor if r.number == fallback.reply), None)
            if not self._start(floor, focus, fallback, left, now, reply=False, seated=seated):
                return fallback
            return None
        return self._investigate(floor, seated, now, elapsed)

    def sent(self, line, now):
        self.sending = line, self.book.last, now
