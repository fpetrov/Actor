"""Respond to delivered council speech and raise questions from one player's evidence."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re

from . import hunting, pb
from .actions import printable
from .council_facts import PLACES, line_matches_observations
from .dialogue import LANDMARKS, SIGHT_CLAIM, normalize, phrase, Statement
from .handbook import MEETING_LETTERS, handbook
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
_SHADOW = re.compile(r"\b(?:тень|силуэт\w*|мелькнул\w*)\b")
_COMPANY = re.compile(r"\b(?:пересек\w*|встретил\w*|были (?:вместе|рядом)|с [\w-]+ (?:ночью |днем )?был\w*)\b")
_NIGHT = re.compile(r"\b(?:ночью|ночь|ночи|до рассвета|под утро)\b")
_WITH_US = re.compile(r"\b(?:когда мы|рядом со мной|вместе со мной)\b")
_RUNE = re.compile(r"\bрун\w*\b")
_WOUND = re.compile(r"\b(?:ран[ауые]|ранил\w*|ранен\w*|удар\w*|погиб\w*|убил\w*)\b")
_BEAST = re.compile(r"\b(?:звер\w*|вампир\w*|оборот\w*|монстр\w*|чудовищ\w*|преврат\w*|превращ\w*|напад\w*|погон\w*|преслед\w*|убегал\w*)\b")
_PLAN = re.compile(r"\b(?:пойд\w*|остан\w*|вместе|встреч\w*|встрет\w*|провер\w*|прикро\w*|"
                   r"помо\w*|держ\w*|дежур\w*|подежур\w*|присоедин\w*|составишь компанию)\b")
_PAST = re.compile(r"\b(?:был\w*|видел\w*|заметил\w*|слышал\w*|ходил\w*|делал\w*|проверял\w*|"
                   r"встречал\w*|встретил\w*|помогал\w*|помог(?:ла|ли)?|держал\w*|дежурил\w*)\b")
_SIGHT_PRIORITY = {"sight_attack": 0, "sight_change": 0, "sight_rune": 1, "sight_marked": 2}
_PUBLIC_QUOTE = re.compile(r"\b(?:сказал[аи]?|говорил[аи]?|написал[аи]?|пишет|говорит|говоришь|утверждал[аи]?)\b"
                           r"\s*,?\s*(?:что\s+)?(?P<words>[а-я][^.!?]*)")
_ACCUSATION_ACTION = (r"(?:снял[а]?|взял[а]?|забрал[а]?|собрал[а]?)\b[^.!?]{0,32}\bрун\w*"
                      r"|(?:напал[а]?|ранил[а]?|убил[а]?|превратил(?:ся|ась))\b"
                      r"|(?:и есть |это )?(?:волк|оборотень|монстр|вампир|зверь|предатель)\b")
_ACCUSATION_ADVERBS = r"(?:(?:сам[а]?|ведь|точно|же|ночью|вчера|тогда|только что)\s+){0,3}"
_DIRECT_ACCUSATION = re.compile(r"\bты\s+" + _ACCUSATION_ADVERBS + r"(?:" + _ACCUSATION_ACTION + r")")
_NAMED_ACCUSATION = re.compile(_ACCUSATION_ADVERBS + r"(?:" + _ACCUSATION_ACTION + r")")
_DEFENCE_STANCE = re.compile(r"\b(?:не (?:зверь|монстр|волк|оборотень|вампир|"
                            r"снимал\w*|снял\w*|брал\w*|взял\w*|ран[ие]л\w*|нападал\w*|превращал\w*)"
                            r"|ошиб(?:ся|лась|аешься|аетесь)|перепутал\w*|моя версия|"
                            r"алиби|был[аи]?|ш[её]л|шла|ходил\w*|стоял\w*|"
                            r"работал\w*|делал\w*|выполнял\w*|чинил\w*)\b")
_CHECKS = {
    "verify_detail": re.compile(r"\b(?:где|какого алтаря|какой алтарь|что именно|в какой момент|когда именно|"
                                r"на ч[её]м основано|какая деталь)\b"),
    "verify_witness": re.compile(r"\b(?:кто (?:ещ[её] )?(?:(?:мог|может) )?"
                                 r"(?:видел\w*|видеть|подтвердить|был рядом)|"
                                 r"кто был рядом|друг(?:ой|ие) свидетел\w*|есть ли свидетел\w*)\b"),
}
_SPEAK_GAP = .85
_DISCOURSE = {"да", "нет", "ладно", "хорошо", "ага", "так", "тогда", "ок", "согласен", "согласна", "постой", "стой"}
_TURNS = {
    "table_opening": "Предложи держаться вместе этой ночью, чтобы прикрыть друг друга.",
    "report": "Скажи, какую важную улику ты сам заметил. Сохрани имя и сам факт. "
              "Если уместно, спроси одного свидетеля, что он может подтвердить.",
    "exchange": "Продолжи разговор с тем, кто тебе ответил. Уточни непроверенную деталь или договорись о следующем действии. "
                "Если уже договорились и добавить нечего, скажи ПРОПУСК.",
    "agreement": "Ответь на уточнение об общем плане. Предложи, когда встретиться или что взять. "
                 "Если уже договорились, выведи ПРОПУСК.",
    "answer": "Ответь на сам вопрос. Если нужно, задай конкретный встречный вопрос по имени.",
    "opening": "Спроси о конкретном ночном событии, которое вы могли видеть оба.",
    "defence": "Тебя обвиняют лично. Сначала ответь по существу: оспорь обвинение или дай алиби на этот момент. "
               "Можешь предложить другую версию. Встречный вопрос уместен после ответа. Не выдавай роль.",
    "verify_detail": "Спроси автора обвинения об одной конкретной детали из предложенного вопроса "
                     "и сохрани обращение по имени.",
    "verify_witness": "Спроси автора обвинения, кто ещё мог видеть событие или подтвердить его слова. "
                      "Сохрани обращение по имени.",
    "bluff": "Реши, что выгоднее твоей роли сейчас: ложная версия, проверочный вопрос или пауза. "
             "Если блеф может изменить ход обсуждения, риск разоблачения допустим. "
             "Увяжи версию с тем, что уже знают участники. Если выигрыша нет, выведи ПРОПУСК.",
    "follow": "Уточни, что говорящий видел в момент события и какая деталь позволит сверить его слова.",
    "reaction": "Уточни одно показание: что произошло, кого удалось узнать или относятся ли версии к одному событию.",
}


def _lead(words):
    if _RUNE.search(words):
        return "rune"
    if _WOUND.search(words) or _HEAL.search(words):
        return "wound"
    if _BEAST.search(words) or _SHADOW.search(words):
        return "beast"
    if _NIGHT.search(words) and _COMPANY.search(words):
        return "company"
    return ""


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


def _cooperation_question(text):
    for clause in re.findall(r"[^.!?]+\?", normalize(text)):
        if _PLAN.search(clause) and not _PAST.search(clause):
            return True
    return False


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
    fallback: Line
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
        self.requests = self.initiative_requests = 0
        self.voluntary = 0
        self.invitation = 0
        self.cover = ""
        self.inventory = ()

    def close(self):
        if self.pending:
            self.pending.task.cancel()
            self.pending = None
        self.sending = None

    def _sightings(self):
        b = self.book
        return sorted(((ref, kind) for ref, kind in b.direct.items() if ref in b.names and kind in SIGHT_CLAIM),
                      key=lambda sight: _SIGHT_PRIORITY.get(sight[1], 3))

    def _facts(self):
        b = self.book
        facts = []
        for ref, kind in self._sightings():
            statement = phrase(Statement(SIGHT_CLAIM[kind], ref), b.names)
            if sight := b.sight_places.get((ref, kind)):
                day, place = sight
                statement += f" Я наблюдал это {PLACES[place]} (день {day})."
            facts.append(statement)
        facts += [f"Я перевязал раны. Пациент — {b.names[ref]}, день {day}, "
                  + ("ночью." if phase == "night" else "днём.")
                  for day, phase, ref in sorted(b.treatments, reverse=True) if ref in b.names]
        facts += [self._night_fact(ref, kind) for _, ref, kind in b.last_night()[:6]]
        facts += [f"Ночью мы пересеклись. Второй игрок — {b.names[ref]}."
                  for ref in sorted({ref for _, phase, ref in b.encounters if phase == "night"})[:5]]
        return [*facts, "Дневной маршрут. " + self._where(activity=True)]

    def _night_fact(self, ref, kind):
        name = self.book.names[ref]
        if kind == "wound":
            return f"Ночью видел раненого. Это {name}."
        return f"Ночью заметил зверя. В тот момент рядом — {name}."

    def _night_answer(self, text, speaker, recipients):
        b = self.book
        if b.cursed or not _NIGHT.search(text):
            return ""
        if _WHERE.search(text) or re.search(r"\bс кем\b", text):
            for _, ref, kind in b.last_night():
                if kind == "beast" or not _BEAST.search(text):
                    return self._night_fact(ref, kind)
            for _, phase, ref in sorted(b.encounters, reverse=True):
                if phase == "night":
                    return f"Ночью мы пересеклись. Второй игрок — {b.names[ref]}."
            return "Ночной маршрут точно не помню."
        if recipients and _WITH_US.search(text) and _BEAST.search(text):
            if any(ref == speaker and kind == "beast" for _, ref, kind in b.last_night()):
                return "Да, я видел зверя, пока мы были рядом."
            return "За этот момент не поручусь. Кого ты смог узнать?"
        return ""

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
        if night := self._night_answer(text, row.speaker, recipients):
            return night
        if row.intent == "ask_where" or _WHERE.search(text):
            if _NIGHT.search(text):
                return ""
            return self._cover() if b.cursed else self._where(activity=True)
        if not b.cursed and (row.intent == "ask_opinion" or _OPINION.match(stance) or _AGENDA.match(stance)
                             or recipients and re.search(r"\b(?:кого|на кого)\b.*\bподозрева\w*", text)):
            for ref, kind in self._sightings():
                if ref in seated and ref not in b.cleared and kind in SIGHT_CLAIM:
                    return phrase(Statement(SIGHT_CLAIM[kind], ref), b.names)
            account = next((r for r in reversed(floor) if r.number < row.number and r.note.first_hand
                            and r.subject in seated - {b.me} and r.subject not in b.cleared), None)
            if account:
                return f"Прозвучало имя «{b.names[account.subject]}». Хочу сверить показания."
        if b.cursed and re.search(r"\b(?:алиби|твою версию|твои слова)\b", text):
            return self._cover()
        if recipients and re.search(r"\bкогда мы (?:встретил\w*|пересек\w*)\b", text):
            if any(ref == row.speaker and (phase == "night" if _NIGHT.search(text) else day == b.day)
                   for day, phase, ref in b.encounters):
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

    def _followed_up(self, floor, point):
        return any(row.number > point.number and point.speaker in (question(row, self.book.names) or ())
                   for row in floor)

    def _accused(self, row):
        """Resolve a public accusation for dialogue without promoting it to a sighting."""
        if row.note.concern and row.subject != row.speaker:
            return row.subject
        b = self.book
        names = sorted(b.lexicon.names.items(), key=lambda item: -len(item[0]))
        for sentence in re.findall(r"[^.!?]+", normalize(row.words)):
            clause = sentence.strip()
            if re.search(r"\b(?:если|не видел\w*|не знаю|не уверен\w*|не думаю)\b", clause):
                continue
            for name, ref in names:
                if not clause.startswith(name):
                    continue
                address = re.match(r"^(?:\s*[,—:]\s*|\s+(?=(?:ты|я|мы)\b))", clause[len(name):])
                if address:
                    body = clause[len(name) + address.end():]
                    if ref and ref != row.speaker and _DIRECT_ACCUSATION.search(body):
                        return ref
                    break
            # An unclassified third-person remark must put the named player
            # in the action. Leave tentative asides to the ordinary discussion.
            if "по-моему" in clause:
                continue
            suspects = set()
            for name, ref in b.lexicon.names.items():
                if ref and ref != row.speaker and re.search(
                        r"(?<!\w)" + re.escape(name) + r"\s+" + _NAMED_ACCUSATION.pattern, clause):
                    suspects.add(ref)
            if len(suspects) == 1:
                return suspects.pop()
        return 0

    def _unanswered_accusation(self, floor, now):
        b = self.book
        answered = {normalize(row.words) for row in floor if row.number in b.replied}
        return next((row for row in reversed(floor)
                     if .45 <= now - row.when <= 24 and self._accused(row) == b.me
                     and normalize(row.words) not in answered), None)

    def _defence(self, row):
        b = self.book
        lead = _lead(normalize(row.words))
        denial = {"rune": "Я руну не снимал.", "wound": "Я никого не ранил."}.get(lead, "Я не зверь.")
        account = self._cover() if b.cursed else self._where() if b.stop.place else ""
        follow_up = "" if lead == "rune" else f"{b.names[row.speaker]}, где ты меня видел?"
        text = " ".join(part for part in (denial, account, follow_up) if part)
        return Line(text if self._valid(text) else denial, "defence", row.number)

    def _check_accusation(self, floor, seated, now):
        b = self.book
        for row in reversed(floor):
            if now - row.when > 18:
                break
            suspect = self._accused(row)
            if suspect not in seated:
                continue
            listeners = sorted(seated - {row.speaker, suspect})
            if b.me not in listeners[:2]:
                continue
            rank = listeners.index(b.me)
            if now - row.when < 3 + 2 * rank:
                continue
            topic = "verify_detail" if rank == 0 else "verify_witness"
            if (topic, row.number) in self.used:
                continue
            pattern = _CHECKS[topic]
            if any(other.number > row.number and row.speaker in (question(other, b.names) or ())
                   and pattern.search(normalize(other.words)) for other in floor):
                continue
            author = b.names[row.speaker]
            if rank == 0:
                words = normalize(row.words)
                known_place = any(normalize(place) in words for place in LANDMARKS.values())
                if _lead(words) == "rune" and not known_place:
                    detail = ("у какого алтаря это могло случиться?" if row.words.endswith("?")
                              else "у какого алтаря ты видел снятие руны?")
                else:
                    detail = "что именно ты видел сам?"
            else:
                detail = "кто ещё мог видеть этот момент?"
            text = f"{author}, {detail}"
            if self._valid(text):
                return Line(text, topic, row.number)
        return None

    def _options(self, floor, seated, now, elapsed):
        b = self.book
        peers = seated - {b.me}
        if not peers:
            return []
        claims = [r for r in floor if r.speaker in peers]
        rank = sorted(seated).index(b.me)
        if elapsed < 4.5 + .55 * rank or floor and now - floor[-1].when < 1.8 + .33 * rank:
            return []
        result = []
        if "report" not in self.used and not b.cursed:
            for ref, kind in self._sightings():
                if ref in peers and kind in SIGHT_CLAIM:
                    result.append(Line(phrase(Statement(SIGHT_CLAIM[kind], ref), b.names), "report"))
                    break
        if ("opening" not in self.used and elapsed >= 6 + 1.4 * rank
                and (not floor or now - floor[-1].when >= 6 + rank)):
            for _, peer, kind in b.last_night():
                if peer not in peers or self._night_discussed(floor, peer, kind):
                    continue
                name = b.names[peer]
                if kind == "wound":
                    words = f"{name}, когда тебя ранили ночью, удалось разглядеть, кто это был?"
                else:
                    words = f"{name}, ты тоже видел зверя, когда мы ночью были рядом?"
                result.append(Line(words, "opening"))
                break
        for point in reversed(claims):
            key = ("follow", point.number)
            if key in self.used or self._accused(point) or question(point, b.names) != ():
                continue
            # Give participants a deterministic order from the public roster.
            # Several seats can consider the same claim, but one question is enough.
            order = sorted(seated - {point.speaker}, key=lambda ref: (ref < point.speaker, ref))
            if now - point.when < 1.6 + 1.35 * order.index(b.me):
                continue
            if self._followed_up(floor, point):
                continue
            if follow := self._clarify(point):
                result.append(follow)
            if len(result) >= 3:
                break
        public = {normalize(r.words) for r in floor}
        return [line for line in result if self._valid(line.text) and normalize(line.text) not in public
                and (line.topic == "follow" or line.topic not in self.used)][:3]

    def _monster_tactic(self, floor, seated):
        b = self.book
        peers = seated - {b.me}
        claims = [row for row in floor[-7:] if row.speaker in peers and question(row, b.names) == ()]
        accusation = next((row for row in reversed(floor[-7:])
                           if row.speaker in peers and self._accused(row) == b.me), None)
        if accusation:
            return ("Тебя обвиняют. Сравни риск молчания и риск блефа. Можешь дать алиби, оспорить "
                    "показание или предложить другую версию, даже если свидетель может её опровергнуть.",
                    accusation.speaker)
        nearby = {ref for day, phase, ref in b.encounters if phase == "night" and day >= b.day - 1
                  and ref in seated - {b.me}}
        if len(nearby) == 1:
            return ("Можешь исказить встречу с этим игроком, когда это отведёт подозрение. "
                    "Прикинь, что другой игрок сможет возразить, и стоит ли выигрыш риска.", next(iter(nearby)))
        suspicion = next((row for row in reversed(claims) if row.note.concern and row.subject in peers), None)
        if suspicion:
            return ("Тебя сейчас не обвиняют. Можешь первым развить чужое подозрение и выдать "
                    "правдоподобную ложную версию, если это поможет изгнать мирного. "
                    "Учитывай, что другие уже сказали о нём.", suspicion.subject)
        encounters = sorted(ref for ref in peers if any(day >= b.day - 1 and seen == ref
                            for day, _, seen in b.encounters))
        if encounters:
            target = encounters[(b.me + b.day) % len(encounters)]
            return ("Ты пока вне подозрений. Можешь первым предложить версию о встрече с этим игроком. "
                    "Реши, поможет ли это вывести его на голосование и стоит ли риск того, что он возразит.",
                    target)
        return "Если нет повода даже для собственной версии, выжди или уточни услышанное.", 0

    def _start(self, floor, focus, fallback, left, now, *, reply, seated, known=""):
        model = self.model
        if not model or model.failed or left < 2.2:
            return False
        used, limit = (self.requests - self.initiative_requests, 14) if reply else (self.initiative_requests, 6)
        if used >= limit:
            return False
        b = self.book
        intent = fallback.topic
        context = {"имя": b.names[b.me], "роль": "монстр" if b.cursed else "мирный житель",
                   "задача": _TURNS[intent], "участники": [b.names[ref] for ref in sorted(seated)],
                   "личная память": self._facts(), "публичный разговор": [
                       [b.names[row.speaker], row.words] for row in floor[-7:]],
                   "места для встречи": list(PLACES.values()),
                   "предметы в твоей сумке": [item.name for item in handbook().items if item.id in self.inventory]}
        if intent == "table_opening":
            peers = sorted(seated - {b.me})
            met = {ref for day, phase, ref in b.encounters if day == b.day and phase == "day"}
            choices = [ref for ref in peers if ref in met] or peers
            context["кому предложить помощь"] = b.names[choices[(b.me + b.day) % len(choices)]]
            place = next((place for place in reversed(b.stops) if place in PLACES), b.stop.place or "belfry")
            context["место встречи"] = PLACES[place]
        if focus:
            context["вопрос" if reply else "реплика"] = [b.names[focus.speaker], focus.words]
            if intent == "agreement":
                context["обсуждение плана"] = True
            elif reply and _cooperation_question(focus.words):
                context["обсуждение плана"] = True
                context["задача"] = ("Тебе предлагают совместное дело. Согласись, откажись или предложи конкретную поправку. "
                                     "Если нужен встречный вопрос, спроси по имени, где или когда встретиться или кто что возьмёт.")
                if not b.cursed and ("AshSeal" in self.inventory or {"Crossbow", "Bolt"} <= set(self.inventory)):
                    context["задача"] += (" Для охоты предложи свою роль с тем, что есть в сумке. "
                                          "Если потеряете друг друга, договоритесь, как отойти или помочь раненому.")
        if b.cursed:
            if intent == "bluff":
                context["инициатива монстра"] = True
            tactic, suspect = self._monster_tactic(floor, seated)
            context["тактика роли"] = tactic
            if suspect:
                context["возможная цель сомнения"] = b.names[suspect]
                context["что этот игрок уже сказал на сходе"] = [r.words for r in floor if r.speaker == suspect][-3:]
            public = [row.words for row in floor if row.speaker == b.me]
            context["твоя версия"] = " ".join(public[-3:]) if public else self._cover()
        if known or not reply and fallback.text and intent != "defence":
            context["проверенный контекст"] = known or fallback.text
        loop = asyncio.get_running_loop()
        budget = min(getattr(model, "budget", 3.3), left - .65)
        self.requests += 1
        if not reply:
            self.initiative_requests += 1
        deadline = loop.time() + budget
        if start_turn := getattr(model, "start_turn", None):
            task = start_turn(context, deadline)
        else:
            task = loop.create_task(model.ask(context, deadline))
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
            if sentence_start and after.startswith(","):
                following = re.match(r",\s*([А-ЯЁ][а-яё]+)\b", after)
                if name in _DISCOURSE or following and normalize(following[1]) in b.lexicon.names:
                    continue
            if name not in known and not any(name == stem + ending for stem in stems - {""}
                                             for ending in ("у", "ом", "ой", "е", "а", "ы", "и", "ь")):
                return False
        return True

    @staticmethod
    def _mentioned(text, aliases):
        return {ref for name, ref in aliases.items() if ref
                and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text)}

    def _keeps_sighting(self, words, fallback):
        b = self.book
        verified = normalize(fallback)
        kind = _lead(verified)
        suspects = self._mentioned(verified, b.lexicon.names)
        for statement in re.findall(r"[^.!?]+[.!?]*", normalize(words)):
            if statement.endswith("?") or self._mentioned(statement, b.lexicon.accusative) != suspects:
                continue
            if kind and _lead(statement) == kind or not kind and "зеркал" in statement:
                return True
        return False

    def _quotes_public_record(self, text, floor, focus):
        b = self.book
        for clause in re.findall(r"[^.!?]+", text):
            quote = _PUBLIC_QUOTE.search(clause)
            if not quote:
                continue
            before = clause[:quote.start()]
            speakers = self._mentioned(before, b.lexicon.accusative)
            if not speakers and focus and re.search(r"\b(?:ты|вы)\b", before):
                speakers = {focus.speaker}
            if not speakers:
                continue
            evidence = {term[:5] for term in re.findall(r"[а-я]{4,}", quote["words"])
                        if term not in ("когда", "тогда", "почему", "только", "кажется", "сегодня", "ночью")}
            if evidence and not any(
                    row.speaker in speakers and evidence <= {
                        term[:5] for term in re.findall(r"[а-я]{4,}", normalize(row.words))}
                    for row in floor):
                return False
        return True

    def _plausible_reply(self, text, request):
        b = self.book
        focus, fallback = request.focus, request.fallback
        if (request.reply and not b.cursed and _NIGHT.search(normalize(focus.words))
                and not _cooperation_question(focus.words)):
            verified = normalize(fallback.text)
            night_fact = _lead(verified)
            if night_fact and _lead(text) != night_fact:
                return False
            if not night_fact and not _NIGHT.search(text) and not _COMPANY.search(text):
                return False
            named = self._mentioned(verified, b.lexicon.names)
            mentioned = self._mentioned(text, b.lexicon.accusative)
            if not named <= mentioned:
                return False
        if request.reply and (focus.intent == "ask_where" or _WHERE.search(normalize(focus.words))):
            landmarks = ("лавк", "инженер", "звонниц", "мельниц")
            known = next((name for name in landmarks if name in normalize(fallback.text)), None)
            if known and known not in text:
                return False
        if request.reply and _VOTE_TOPIC.search(normalize(focus.words)) and not _VOTE_ANSWER.search(text):
            if not any(ref in b.others and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text)
                       for name, ref in b.lexicon.accusative.items()):
                return False
        claims_sight = re.search(r"(?:^|\bя )(?:(?:сам[а]?|лично) )?(?:видел[аи]?|заметил[аи]?)\b", text)
        if b.cursed or not claims_sight:
            return True
        if re.search(r"\b(?:тень|силуэт\w*)\b", text):
            return any(row.mode in ("sight_beast", "sight_veiled") and row.day >= b.day - 1 for row in b.turns)
        return bool(b.direct or b.encounters or b.night_events)

    def _answering(self, floor, seated, now):
        b = self.book
        group = None
        for row in reversed(floor):
            if (row.speaker == b.me or row.number in b.replied
                    or normalize(row.words) in hunting.OFFER_BY_TEXT):
                continue
            audience = question(row, b.names)
            if audience == () or audience and b.me not in audience:
                continue
            peers = sorted((seated - {row.speaker}) if audience is None else seated.intersection(audience))
            if now - row.when >= .25 + .34 * peers.index(b.me):
                if audience:
                    return row, audience
                group = row
        return group, None

    def _night_discussed(self, floor, peer, kind):
        for row in floor:
            text = normalize(row.words)
            if (_NIGHT.search(text) and _lead(text) == kind
                    and (row.speaker == peer or peer in (question(row, self.book.names) or ()))):
                return True
        return False

    def _clarify(self, row):
        author = self.book.names[row.speaker]
        text = normalize(row.words)
        lead = _lead(text)
        if lead == "rune":
            if row.note.first_hand or re.search(r"\b(?:сам[аи]? видел\w*|на моих глазах|видел\w*, как)\b", text):
                words = f"{author}, кто ещё мог видеть, как сняли руну?"
            else:
                words = f"{author}, ты видел сам момент, когда сняли руну?"
        elif lead == "wound":
            words = f"{author}, кто был рядом в момент ранения?"
        elif lead == "beast":
            words = (f"{author}, что именно удалось разглядеть?" if _SHADOW.search(text)
                     else f"{author}, ты видел, откуда появился зверь?")
        elif lead == "company":
            words = f"{author}, в какой момент ночи вы были вместе?"
        else:
            return None
        return Line(words, "reaction", row.number)

    def _review(self, floor, seated, now, left):
        if not floor:
            return
        b, row = self.book, floor[-1]
        key = ("review", row.number)
        if (row.speaker not in seated - {b.me} or key in self.used or row.words.endswith("?")
                or self._accused(row) or question(row, b.names) != () or self._followed_up(floor, row)):
            return
        fallback = self._clarify(row)
        if fallback is None:
            return
        listeners = sorted(seated - {row.speaker}, key=lambda ref: (ref < row.speaker, ref))
        rank = listeners.index(b.me)
        delay = 1.95 + 1.8 * rank
        if rank < 2 and delay <= now - row.when <= 12.:
            self.used.add(key)
            if not self._start(floor, row, fallback, left, now, reply=False, seated=seated):
                return fallback

    def _continue_thread(self, floor, seated, now):
        if not floor or now - floor[-1].when < 4.5 + .85 * sorted(seated).index(self.book.me):
            return None
        first = {}
        fallback = None
        for point in reversed(floor):
            if now - point.when > 45:
                break
            if (point.speaker not in seated - {self.book.me} or ("follow", point.number) in self.used
                    or question(point, self.book.names) != () or self._followed_up(floor, point)):
                continue
            if point.note.first_hand and point.subject in self.book.names:
                recent = first.setdefault(point.speaker, point)
                if recent.subject != point.subject:
                    names = self.book.names
                    words = f"{names[point.speaker]}, два имени — {names[point.subject]} и {names[recent.subject]}. Это один случай?"
                    if self._valid(words):
                        return Line(words, "reaction", recent.number)
            if fallback is None and not self._accused(point):
                fallback = self._clarify(point)
        return fallback

    def _initiative_overtaken(self, request, floor):
        focus = request.focus
        newer = [row for row in floor if row.number > request.cursor and row.speaker != self.book.me]
        if focus is None:
            return bool(newer and request.fallback.topic in ("opening", "table_opening"))
        if pattern := _CHECKS.get(request.fallback.topic):
            return any(focus.speaker in (question(row, self.book.names) or ())
                       and pattern.search(normalize(row.words)) for row in newer)
        if self._followed_up(floor, focus):
            return True
        # A factual update to the same lead invalidates a drafted question.
        # An unrelated reply elsewhere on the floor does not.
        place = next((loc for loc in LANDMARKS.values() if loc in normalize(focus.words)), None)
        return any(row.speaker == focus.speaker or row.subject == focus.speaker
                   or place and place in normalize(row.words) for row in newer)

    def _question_recipients(self, text):
        names = {normalize(name): ref for ref, name in self.book.names.items()}
        for clause in re.findall(r"[^.!?]+[.!?]*", text):
            if clause.endswith("?"):
                return _clause_audience(clause, names)
        return ()

    def _initiative(self, floor, options, left, now, seated):
        if not options:
            return None
        fallback = options[0]
        focus = next((r for r in floor if r.number == fallback.reply), None)
        if not self._start(floor, focus, fallback, left, now, reply=False, seated=seated) and fallback.text:
            return fallback
        return None

    def _exchange(self, floor, now):
        if not self.invitation or not floor:
            return None
        opening = next((row for row in reversed(floor) if row.number == self.invitation), None)
        if opening is None or now - opening.when > 28:
            self.invitation = 0
            return None
        recipients = question(opening, self.book.names) or ()
        for answer in reversed(floor):
            if answer.number <= opening.number:
                break
            if (answer.speaker in recipients and now - answer.when >= .8
                    and answer.when - opening.when <= 24):
                self.invitation = 0
                topic = "agreement" if _cooperation_question(opening.words) else "exchange"
                return Line("", topic, answer.number)
        return None

    def ready_to_vote(self, view, now):
        if (view.phase != "discussion" or self.day != self.book.day or self.pending or self.sending
                or getattr(self.model, "busy", False) or not view.available(pb.ACTION_KIND_READY_TO_VOTE)):
            return False
        elapsed = view.discussion_seconds - view.watch.phase_seconds_left
        if elapsed < (30 if self.book.day == 1 else 45):
            return False
        b = self.book
        seated = {seat.person_ref for seat in view.council.seats if seat.person_ref in b.names}
        if b.me not in seated:
            return False
        floor = self._floor()
        if floor and (now - floor[-1].when < 12 or self._unanswered_accusation(floor, now)):
            return False
        row, audience = self._answering(floor, seated, now)
        return not (row and audience and now - row.when < 24)

    def _floor(self):
        b = self.book
        return [r for r in b.turns if r.day == b.day and r.mode == "council" and not r.target
                and r.speaker in b.names and r.words]

    def turn(self, view, now):
        b = self.book
        if self.day != b.day:
            self.close()
            self.day = b.day
            self.used.clear()
            self.requests = self.initiative_requests = self.voluntary = 0
            self.invitation = 0
            self.cover = ""
        seated = {s.person_ref for s in view.council.seats if s.person_ref in b.names}
        if b.me not in seated:
            return None
        floor = self._floor()
        self.inventory = tuple(slot.item for slot in view.watch.inventory if slot.count)
        if self.sending:
            line, cursor, sent_at = self.sending
            echo = next((r for r in floor if r.speaker == b.me and r.number > cursor and r.words == line.text), None)
            if echo:
                if line.topic in ("answer", "defence"):
                    b.replied.add(line.reply)
                else:
                    self.used.add((line.topic, line.reply))
                    self.used.add(("follow", line.reply))
                    self.used.add(line.topic)
                    self.voluntary += 1
                    if line.topic in ("table_opening", "opening", "report") and question(echo, b.names):
                        self.invitation = echo.number
                self.sending = None
            elif now - sent_at < 2.2:
                return None
            else:
                self.sending = None
        left = view.watch.phase_seconds_left
        if left <= .24 or now - b.last_send < _SPEAK_GAP:
            return None
        row, audience = self._answering(floor, seated, now)
        accusation = self._unanswered_accusation(floor, now)
        if self.pending:
            request = self.pending
            focus, fallback, task = request.focus, request.fallback, request.task
            addressed_overtakes_group = request.reply and audience and row != focus and question(focus, b.names) is None
            accusation_overtakes = accusation and fallback.topic != "defence"
            initiative_overtaken = not request.reply and fallback.topic != "defence" and (
                row or self._initiative_overtaken(request, floor))
            if accusation_overtakes or addressed_overtakes_group or initiative_overtaken:
                task.cancel()
                self.pending = None
            elif task.done() or now >= request.expires or left <= .65:
                self.pending = None
                if not task.done():
                    task.cancel()
                    words = ""
                else:
                    words = "" if task.cancelled() else task.result().strip().strip('«»"')
                if fallback.topic == "table_opening":
                    question_end = words.find("?")
                    if question_end >= 0:
                        words = words[:question_end + 1]
                normalized = normalize(words).strip("!?.")
                repeated = any(normalize(r.words).strip("!?.") == normalized for r in floor)
                attributed = any(words.lower().startswith(name.lower() + ":") for name in b.names.values())
                own_name = normalize(b.names[b.me])
                wrong_speaker = bool(re.search(r"(?<!\w)" + re.escape(own_name) + r"(?!\w)", normalized))
                exposed_role = b.cursed and re.search(
                    r"\bя (?:(?:сам|сама|и есть|тот самый) )?(?:вампир|монстр|оборотень|волк|превратилс[яась]+)\b",
                    normalized)
                generic = normalized.startswith(("по этому вопросу", "у меня нет надежных наблюдений",
                                                 "давайте обсудим", "пока не могу сказать"))
                valid = (self._valid(words) and not repeated and not attributed and not wrong_speaker
                         and not exposed_role and not generic
                         and not normalized.startswith("пропус") and re.search(r"[а-яА-ЯёЁ]{2}", words)
                         and self._uses_known_names(words) and self._plausible_reply(normalized, request)
                         and self._quotes_public_record(normalized, floor, focus))
                if valid:
                    address = focus.speaker if focus else 0
                    planning = fallback.topic in ("table_opening", "agreement") or (
                        request.reply and _cooperation_question(focus.words))
                    valid = line_matches_observations(normalize(words), b, planning=planning,
                                                      address=address, inventory=self.inventory)
                if not request.reply:
                    if valid and fallback.topic == "defence":
                        valid = any(not clause.endswith("?") and _DEFENCE_STANCE.search(clause)
                                    for clause in re.findall(r"[^.!?]+[.!?]*", normalize(words)))
                    if valid and (pattern := _CHECKS.get(fallback.topic)):
                        valid = (words.count("?") == 1 and words.endswith("?")
                                 and focus.speaker in (self._question_recipients(words) or ())
                                 and bool(pattern.search(normalized)))
                    if valid and fallback.topic in {"opening", "follow", "reaction"}:
                        required = self._question_recipients(fallback.text)
                        recipients = self._question_recipients(words)
                        valid = bool(required and recipients and set(required) <= set(recipients)
                                     and words.endswith("?") and words.count("?") == 1)
                        lead = _lead(normalize(fallback.text))
                        if lead:
                            valid = valid and _lead(normalized) == lead
                    if valid and fallback.topic == "table_opening":
                        valid = bool(self._question_recipients(words) and _cooperation_question(words))
                    if valid and fallback.topic == "exchange":
                        valid = bool(self._question_recipients(words) or _lead(normalized) or _PLAN.search(normalized))
                    if valid and fallback.topic == "agreement":
                        valid = not _PAST.search(normalized)
                    if valid and fallback.topic == "bluff" and words.endswith("?"):
                        valid = bool(re.search(r"[.!]\s+\S", words) or _lead(normalized)
                                     or re.search(r"\b(?:алиби|свидетел\w*|верси\w*|подозр\w*|противореч\w*)\b",
                                                  normalized))
                    if valid and fallback.topic == "report":
                        valid = self._keeps_sighting(words, fallback.text)
                    if valid:
                        return Line(words, fallback.topic, fallback.reply)
                    if fallback.text and not any(normalize(r.words) == normalize(fallback.text) for r in floor):
                        return fallback
                    return None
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
        busy = self.model and not self.model.failed and getattr(self.model, "busy", False)
        if accusation:
            defence = self._defence(accusation)
            if busy:
                return defence if now - accusation.when >= 3 or left <= 3 else None
            return self._initiative(floor, (defence,), left, now, seated)
        if busy and left > 2.2:
            return None
        if row:
            known = self._answer(row, audience, floor, seated)
            fallback = Line(known if self._valid(known) else self._fallback(row), "answer", row.number)
            if known and audience and (_HEAL.search(normalize(row.words)) or _COMPANY.search(normalize(row.words))):
                return fallback
            if self._start(floor, row, fallback, left, now, reply=True, seated=seated, known=known):
                return None
            return fallback
        if left < 5 or self.voluntary >= 6:
            return None
        elapsed = view.discussion_seconds - left
        options = self._options(floor, seated, now, elapsed)
        if options and options[0].topic in ("report", "opening"):
            return self._initiative(floor, options, left, now, seated)
        if not floor and b.day == 1 and "table_opening" not in self.used:
            rank = sorted(seated).index(b.me)
            if elapsed >= 7.5 + 3.1 * rank and len(seated) > 1 and self.model and not self.model.failed:
                self.used.add("table_opening")
                return self._initiative(floor, (Line("", "table_opening"),), left, now, seated)
        if (b.cursed and elapsed >= 18 and "bluff" not in self.used and (not floor or now - floor[-1].when >= 6)
                and self.model and not self.model.failed):
            _, suspect = self._monster_tactic(floor, seated)
            if suspect:
                self.used.add("bluff")
                return self._initiative(floor, (Line("", "bluff"),), left, now, seated)
        if check := self._check_accusation(floor, seated, now):
            return self._initiative(floor, (check,), left, now, seated)
        if self.model and not self.model.failed and (exchange := self._exchange(floor, now)):
            return self._initiative(floor, (exchange,), left, now, seated)
        continuation = self._continue_thread(floor, seated, now)
        if continuation:
            return self._initiative(floor, (continuation,), left, now, seated)
        reaction = self._review(floor, seated, now, left)
        if reaction or self.pending:
            return reaction
        return self._initiative(floor, options, left, now, seated)

    def sent(self, line, now):
        self.sending = line, self.book.last, now
