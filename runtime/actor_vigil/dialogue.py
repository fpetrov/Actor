"""A small public vocabulary for Vigil. Unrecognised speech stays untrusted text.

All roles can say the same things. There are no metadata tags, secret tokens,
truth labels, executable payloads or observations from a second perspective.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .actions import Utterance, printable
from .handbook import MEETING_LETTERS

# Actual public landmarks. Do not assume somebody else's workshop is mine.
LANDMARKS = {"shop": "у лавки", "engineer": "у инженера", "belfry": "у звонницы", "mill": "у мельницы"}
MILL = (1215., 733.)

# Keep an agreed plan distinct from a promise to help, a report and a vote.
SAYINGS = {
    "hello": ("Привет! Ты куда?", "Привет. Как у тебя дела?",
              "Здравствуй. Есть минутка?", "Привет! Что в деревне слышно?"),
    "about_orders": ("С заказом уже получилось. А у тебя как?", "Один заказ готов. Чем помочь?"),
    "about_kit": ("Повязка у меня с собой. Ты в порядке?", "Если что, у меня есть повязка."),
    "about_bell": ("К вечеру мне к звоннице. А ты куда?", "На мне сегодня колокол."),
    "about_watch": ("Поглядываю по сторонам. А ты?", "Пока осматриваюсь. Что-то случилось?"),
    "last_stop": ("Если про сегодня, то {place}.", "Меня сегодня можно было встретить {place}.",
                  "Я? Сегодня точно {place}. А что?"),
    "no_stop": ("Даже не знаю, что тут сказать.", "Не хочу путать вас, точно не скажу."),
    "doing_order": ("У меня ещё заказ. А у тебя что?", "Сейчас занимаюсь заказом. Как у тебя?"),
    "doing_work": ("У меня работа в мастерской.", "У меня пока дела в мастерской. А у тебя как?"),
    "doing_trade": ("Мне в лавку за припасами. А тебе?", "Хочу кое-что купить у торговца."),
    "doing_patrol": ("Обхожу деревню. Тихо у вас?", "Ищу припасы и смотрю, кому помочь."),
    "order_done": ("С заказом всё, спасибо за напоминание.", "Готово, мой заказ сдан."),
    "kit_done": ("Есть повязка. Если что, я рядом.", "Повязка у меня. Кому нужна помощь?"),
    "accept_order": ("Хорошо, возьмусь за свой заказ.", "Ладно, займусь заказом."),
    "invite_meet": ("Встретимся {place}?", "Давайте соберёмся {place}."),
    "accept_meet": ("Договорились, жду {place}.", "Иду. Увидимся {place}."),
    "arrived": ("Я уже {place}. Что дальше?", "Я на месте, {place}."),
    "compare": ("Давайте. Кто был у алтарей прямо перед звоном?",
                "Начнём с рун. Кто видел, как их брали?",
                "Хорошо. Давайте по очереди. Кто где был перед сходом?",
                "Я за. Давайте сначала выслушаем тех, кто был у алтаря."),
    "uncertain": ("Пока некого назвать. А ты кого подозреваешь?",
                  "Не хочу гадать. Мне интересно, кто проходил мимо рун.",
                  "Я бы пока без имён. У кого есть зацепка?",
                  "Одних догадок маловато. А у тебя есть версия?"),
    "listening": ("Я здесь. Просто хочу услышать, кто что видел.",
                  "Слушаю вас. Пока не знаю, кому верить. А у тебя есть версия?",
                  "Пока слушаю. Не хочется обвинить своего.",
                  "Я жду, вдруг кто ещё расскажет, что видел. А ты что думаешь?"),
    "check_account": ("Слышу, что говорят. Кто ещё может это подтвердить?",
                      "Я бы сверил показания. Кто-нибудь ещё был рядом?",
                      "По одному рассказу судить трудно. Есть ещё свидетели?",
                      "Хочу понять, кто видел это своими глазами. Кто подтвердит?"),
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
    "spare": ("Поделишься запасной повязкой?", "У меня нет повязки. Дашь одну?"),
    "no_spare": ("Запасной нет. Спроси у других.", "Извини, лишних нет."),
    "lay": ("Одну могу отдать. Положу рядом.", "Есть запасная повязка. Сейчас положу на землю."),
    "ask": ("Кто видел, как снимали руну?", "У алтарей кто-нибудь был?"),
    "repeat": ("Не совсем понятно. Скажи проще, пожалуйста.", "Could you put that another way?"),
    "follow_up": ("Как там твой дозор у алтарей?", "Что у алтарей? Удалось за кем-то проследить?"),
    "nothing": ("Не знаю, кто это.", "Мне пока некого назвать."),
    "confirm": ("Это было у меня на глазах. Кто ещё стоял рядом?", "Я это точно помню. Кто подтвердит?"),
    "unidentified": ("При нападении лица было не разобрать.", "Там был зверь. Кто это, не знаю."),
    "veiled": ("Зеркало не показало лица.", "В зеркале не удалось разглядеть лицо."),
    "deny": ("Я не зверь. Кто видел обратное?", "Я такой же житель, как и вы. Откуда подозрения?"),
    "challenge": ("Откуда ты это знаешь? Кто был рядом?", "Кто ещё это видел? Одних слухов мало."),
    "caution": ("Пока не буду называть имён.", "С обвинениями пока повременю."),
    "basis_guess": ("Это пока догадка. Кто может проверить?", "Это моё предположение. Могу и ошибаться."),
    "basis_public": ("Это имя уже звучало у костра. Я допускаю, что так и было.",
                     "Здесь уже называли это имя. Мне эта версия кажется правдоподобной."),
    "basis_dispute": ("Про меня здесь сказали неправду. Отсюда и подозрение.",
                      "Меня оговорили при всех. Вот почему я сомневаюсь в этих словах."),
    "respond": ("Спешу на помощь. Есть повязка.", "Иду к вам с повязкой."),
    "attend": ("Я займусь раненым. Проверьте, нет ли других.",
               "У меня есть повязка. Этому раненому помогу я."),
    "healed": ("Раненому лучше. Берегите припасы.", "Здесь раненый уже на ногах. Кто ещё ранен?"),
    "relieved": ("Спасибо, мне уже помогли.", "Спасибо за отклик. Я снова на ногах."),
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

# SAYINGS is also the fixed prompt bank for the paraphrase experiment.
# Additional lines may vary the wording, never the source of a claim, its
# certainty, the person named, the location or the scope of a commitment.
# "accuse" is a verbatim server action in FordVillageCouncil.CouncilSpeak.
_MORE = {
    "invite_kit": ("Успеешь до ночи зайти за повязкой?", "Сможешь принести повязку из лавки?"),
    "invite_watch": ("Возьмёшь на себя дозор у алтарей?", "Посмотришь, кто подходит к рунам?"),
    "invite_bell": ("Сможешь созвать сход под вечер?", "До темноты ударишь в колокол?"),
    "accept_kit": ("Хорошо, повязку принесу.", "За повязкой зайду, договорились."),
    "accept_watch": ("Беру дозор у алтарей.", "Ладно, присмотрю за рунами."),
    "accept_bell": ("К вечеру созову сход.", "Колокол беру на себя."),
    "decline": ("Не обещаю. Лучше попроси ещё кого-нибудь.", "Боюсь, не успею."),
    "ready": ("У меня есть повязка. Кому нужна?", "Если понадобится повязка, я здесь."),
    "spare": ("Повязки кончились. У тебя нет лишней?", "Есть лишняя повязка? Поделишься?"),
    "no_spare": ("Лишней повязки у меня нет.", "Не могу поделиться, нет запасной."),
    "lay": ("Держи повязку. Положу здесь.", "Положу повязку рядом с тобой. Подбери."),
    "ask": ("Кто-нибудь заметил, кто брал руны?", "Кого видели у алтарей?"),
    "follow_up": ("Что удалось заметить в дозоре?", "Ну как, у рун кто-нибудь был?"),
    "nothing": ("Никого не могу назвать.", "Пока не знаю, кто это был."),
    "confirm": ("Да, ручаюсь за свои слова. Ещё кто-нибудь видел?", "Это не слух. Кто ещё видел?"),
    "unidentified": ("Зверя видно, лица нет.", "Не разглядеть было, кто напал."),
    "veiled": ("В зеркале лицо скрыто.", "В отражении лица не видно."),
    "deny": ("Вы ошиблись. Зверь не я.", "Я не зверь. С чего вы взяли?"),
    "challenge": ("Есть ещё свидетели?", "Это было при тебе или тебе сказали?"),
    "caution": ("Я лучше выслушаю остальных.", "Оставлю свои догадки при себе."),
    "basis_guess": ("Пока это только версия. Есть другие?", "Это лишь подозрение. Кто ещё что заметил?"),
    "basis_public": ("На сходе уже были такие показания. Я склоняюсь к этой версии.",
                     "Это имя уже упоминали при всех. Думаю, стоит проверить."),
    "basis_dispute": ("Меня здесь обвинили зря. Как верить такому свидетелю?",
                      "Я знаю, что обвинение против меня ложное. Потому и не доверяю."),
    "respond": ("Несу повязку!", "Иду на помощь с повязкой."),
    "attend": ("Эту рану перевяжу я.", "Раненому помогу, повязка есть."),
    "healed": ("Здесь уже лучше. Кому ещё помочь?", "Раненый снова на ногах."),
    "relieved": ("Спасибо, мне повязка больше не нужна.", "Мне уже лучше, спасибо за помощь."),
    "stay": ("Не расходимся? Вдвоём спокойнее.", "Держись поближе, пойдём вместе."),
    "along": ("Договорились, не расходимся.", "Идём вместе."),
    "request": ("Раненый {place}! Несите повязку!", "Раненому нужна повязка {place}!"),
    "summon": ("Можешь помочь? Раненый {place}!", "Принесёшь повязку? Раненый {place}!"),
    "danger": ("Берегитесь! Зверь {place}!", "Зверь {place}! Держитесь подальше!",
               "Не ходите туда! Зверь {place}!", "Чудовище {place}! Осторожно!",
               "Бегите! Зверь {place}!", "Вижу зверя {place}! Прячьтесь!"),
    "alarm": ("Мне нужна повязка! Я {place}!", "Я {place}! Помогите перевязать рану!",
              "У меня рана! Нужна помощь {place}!", "На помощь! Я {place}, нужна повязка!",
              "Кто может меня перевязать? Я {place}!", "Мне плохо! Нужна повязка {place}!"),
    "report": ("Знаю, кто снял руну с алтаря. Это {who}.", "При мне руну забрали с алтаря. Это {who}."),
    "change": ("На моих глазах один из нас стал зверем. Это {who}.", "Я знаю, кто обратился. Это {who}."),
    "recognize": ("При атаке удалось разглядеть лицо. Это {who}.", "Мне знакомо лицо нападавшего. Это {who}."),
    "mirror": ("В моём зеркале видна метка. Это {who}.", "{who} — я вижу метку в зеркале."),
    "alibi": ("В зеркале нет метки. {who} ни при чём.", "{who} — в зеркале метки нет."),
    "relay": ("Мне сказали, что {who} — зверь. Это правда?", "Говорят, зверь — {who}. Кому верить?"),
    "defend": ("{who} и я договорились помогать друг другу. Какие у вас улики?",
               "{who} со мной заодно. Кто может подтвердить обвинение?"),
    "dispute": ("{who}, почему сначала прозвучало другое имя?", "{who}, показания не сходятся. Имена разные."),
    "object": ("{who}, я в этом сомневаюсь. Кто ещё видел?", "{who}, по-моему, это не так. Есть свидетели?"),
    "check": ("Кому известно, где {who}?", "{who} сейчас где, кто знает?"),
}
SPOKEN = {key: forms + _MORE.get(key, ()) for key, forms in SAYINGS.items()}
# Earlier clients conflated discretion with abstention. Keep old transcripts
# readable without committing a speaker to a particular private choice.
_OLD_CAUTION = ("Мне не хватает улик. Я пока воздержусь.", "По одному слуху я голосовать не буду.",
                "Не хватает улик. Пропущу голосование.", "Мне пока не за кого голосовать.")
# First person only, with no question marks, names or added clauses.
WITHDRAWALS = tuple(text + end for end in ("", ".", "!") for text in (
    "Мне уже помогли", "Мне больше не нужна повязка",
    "I no longer need a bandage", "I've already been treated",
))


def public_form(intent: str, seat: int, day: int, at_fire: bool, calls: int = 0) -> int:
    """An observer needn't learn that this speaker previously whispered.

    Only repeated cries for help rotate within a phase. The caller is
    always the patient. A council statement never encodes a prior tell,
    a role, a decision source, or the listener's private observations.
    """
    offset = 2 if at_fire else 4 * calls if intent == "alarm" else 0
    return (seat + day + offset) % len(SPOKEN[intent])


# Both forms convey suspicion to a traveller. Only the formal button text
# performs the resident-facing council action in FordVillageCouncil.
OPINION = "Мне кажется, это {who}."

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
    if statement.intent in QUESTIONS:
        forms = QUESTIONS[statement.intent]
        words = _fill(forms[variation % len(forms)], statement, names)
        if _addressed_question(normalize(words), Lexicon(names)) != statement:
            raise ValueError("Cannot address this speaker unambiguously")
        return words
    variants = SAYINGS[statement.intent]
    return _fill(variants[variation % len(variants)], statement, names)


def _fill(form, statement, names):
    if statement.intent == "last_stop" and statement.place not in LANDMARKS:
        raise ValueError("No observed public landmark to describe")
    value = form.format(who=names.get(statement.subject, ""), place=LANDMARKS.get(statement.place, "рядом"))
    if "{who}" in form and (not statement.subject or not names.get(statement.subject)):
        raise ValueError("This line needs an unambiguous speaker-visible name")
    return value


def normalize(words):
    return " ".join(words.casefold().replace("ё", "е").split())


# Either party can end a directed walk. A group parting from its sponsor
# also cancels an openly accepted invitation, but not a separate agreement.
PARTINGS = frozenset(normalize(text + end) for end in ("", ".", "!") for text in (
    "Разойдёмся", "Не иди за мной", "Дальше я сам", "Дальше я сама",
    "Дальше без меня", "Спасибо, дальше я сам", "Спасибо, дальше я сама", "Не ходи за мной",
    "Можешь идти", "Давайте разойдёмся", "Разделимся", "Хватит за мной ходить",
    "Давай разойдёмся", "Отстань", "Отстаньте", "Не надо за мной", "Дальше я один", "Дальше я одна",
    "Stop following me", "Let's split up", "I'll go alone", "Don't follow me",
))


# The reader and the inventory skill must agree on the complete line.
# A fragment inside a refusal, quotation or errand is never a request.
_ASK_SPARE = frozenset(
    text + end for end in ("", ".", "!", "?") for text in (
        "дай бинт", "дай повязку", "дай мне бинт", "дай мне повязку",
        "дай бинт, пожалуйста", "дай повязку, пожалуйста", "дай бинт пожалуйста",
        "дай повязку пожалуйста", "дашь бинт", "дашь повязку",
        "поделишься бинтом", "поделишься повязкой", "можешь дать бинт", "можешь дать повязку",
    )
)


EXCHANGE = {
    "spare": frozenset(map(normalize, SPOKEN["spare"] + (
        "Поделишься запасной повязкой", "Can I have a spare bandage?",
    ))) | _ASK_SPARE,
    "lay": frozenset(map(normalize, SPOKEN["lay"] + (
        "Одну могу отдать. Положу рядом", "Положу повязку рядом", "I'll drop a spare bandage here.",
    ))),
}


# Keep this finite. Player handles are arbitrary strings, and a bare suffix rule
# would manufacture aliases for other players. Only use what this seat can read.
_ACCUSATIVES = {
    "илья": "илью", "фадей": "фадея", "тихон": "тихона",
    "лука": "луку", "тимофей": "тимофея", "емельян": "емельяна",
    "марта": "марту", "дарья": "дарью", "алена": "алену",
    "савва": "савву", "матвей": "матвея", "лавр": "лавра",
    "прохор": "прохора", "фрол": "фрола", "мирон": "мирона",
    "глеб": "глеба", "кузьма": "кузьму", "данила": "данилу",
    "иней": "инея", "лев": "льва", "луна": "луну", "ян": "яна",
    "рада": "раду", "влас": "власа", "ива": "иву", "тим": "тима",
    "настя": "настю", "андрей": "андрея",
}


class Lexicon(dict):
    def __init__(self, names):
        super().__init__()
        self.names = {}
        self.accusative = {}

        def include(form, who):
            self.accusative[form] = who if self.accusative.get(form, who) == who else 0

        for ref, name in names.items():
            key = normalize(name)
            # Prefer silence if case folding or a missing ё merges names.
            self.names[key] = 0 if key in self.names else ref
            # Keep exact handles as candidates. With both Ян and Яна present,
            # "подозреваю Яна" cannot identify just one of the two.
            include(key, ref)
            base, dot, suffix = key.partition(" · ")
            form = _ACCUSATIVES.get(base)
            if dot and not suffix.isdecimal():
                continue
            if dot:
                include(base, ref if form else 0)
            if form:
                include(form, ref)
                if dot:
                    include(form + dot + suffix, ref)


def vocabulary(names):
    """Build exact matches once per roster. A collision is treated as unknown."""
    words = Lexicon(names)
    def add(text, note):
        key = normalize(text)
        if key in words and words[key] != note:
            words[key] = Statement("unknown")
        else:
            words[key] = note
    for key, forms in EXCHANGE.items():
        for text in forms:
            add(text, Statement(key))
    for key, examples in SPOKEN.items():
        for text in examples:
            if "{place}" in text:
                places = LANDMARKS if key == "last_stop" else {"": "рядом", **LANDMARKS}
                for place, label in places.items():
                    add(text.format(place=label), Statement(key, place=place))
            elif "{who}" in text:
                for ref, name in names.items():
                    add(text.format(who=name), Statement(key, subject=ref))
            else:
                add(text, Statement(key))
    for text in WITHDRAWALS:
        add(text, Statement("relieved"))
    for text in _OLD_CAUTION:
        add(text, Statement("caution"))
    for key, form in (*TESTIMONY, ("accuse", OPINION)):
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
_MEET = re.compile(r"(?:(?:народ|ребята|друзья|эй),? )?(?:давай(?:те)? )?"
                   r"(?:(?:все|вместе) )?(?:встретимся|соберемся|собраться|встретиться|сбор)"
                   r"|(?:let's |shall we |can we )?meet(?: up)?")
_GO = re.compile(r"(?:(?:народ|ребята|друзья|эй),? )?(?:давай(?:те)? )?"
                 r"(?:(?:все|вместе) )?(?:пойдем|пошли|идем|сходим|побежали|пойдемте|"
                 r"давай(?:те)?|го|погнали|иди|идите|подходи|подходите)(?: со мной| вместе)? "
                 r"(?P<destination>к лавке|в лавку|к магазину|к торговцу|к мельнице|на мельницу|"
                 r"к колоколу|к звоннице|к инженеру)"
                 r"|(?:let's go|come|walk with me|shall we go) to (?:the )?(?P<english>shop|mill|bell|belfry|engineer)")
_DESTINATIONS = {
    "к лавке": "shop", "в лавку": "shop", "к магазину": "shop", "к торговцу": "shop",
    "к мельнице": "mill", "на мельницу": "mill", "к колоколу": "belfry", "к звоннице": "belfry",
    "к инженеру": "engineer", "bell": "belfry",
}
_ALARM = re.compile(r"(?:я )?ранен[а]?|помогите(?: мне)?|на помощь|help(?: me)?|i am hurt|i'm hurt")
_AID = re.compile(r"нужна (?:помощь|повязка)|здесь раненый|раненый|(?:we |i )?need (?:help|a bandage)")
_WARNING = re.compile(r"(?:осторожно[, !]+)?(?:зверь|монстр|волк|вампир|wolf|beast|monster)(?: рядом)?")
_DENIAL = re.compile(r"я не (?:зверь|волк|вампир)|i(?: am|'m) not (?:a|the) (?:wolf|beast)")
_WHERE = (r"(?:(?:а |ну )?(?:где (?:ты |вы )?(?:был[аи]?|ходил[аи]?)|(?:ты|вы) где был[аи]?|"
          r"где (?:ты |вы )?пропадал[аи]?|куда (?:ты |вы )?ходил[аи]?)(?: сегодня)?(?: перед (?:сходом|звоном))?|"
          r"where (?:were you|have you been|did you go)(?: today)?)")
_IDEAS = r"(?:мысли|версии|идеи|предположения)"
_ONE_OPINION = (r"(?:(?:ты )?(?:что|че) (?:думаешь|скажешь)|что ты (?:думаешь|скажешь)|как думаешь|"
                rf"какие у тебя {_IDEAS}|есть (?:у тебя )?{_IDEAS})")
_SHORT = (
    ("ask_where", re.compile(_WHERE + r"|(?:ребята,? )?кто где (?:сегодня )?был(?: перед (?:сходом|звоном))?"
                                       r"|where was everyone")),
    ("greeting", re.compile(r"(?:всем )?(?:прив(?:ет(?:ик)?)?|здравствуй(?:те)?|зд[оа]рова|здорово|приветствую|"
                            r"добрый (?:день|вечер)|hi|hello|hey)(?:,? (?:всем|ребята|народ|друзья|there|привет))?")),
    ("ask_work", re.compile(r"(?:(?:привет|эй)[,!]? )?(?:(?:ну |а )?как (?:у (?:тебя|вас) )?дела|"
                           r"чем (?:ты |вы )?(?:занят[аы]?|занимае(?:шься|тесь))|что (?:ты |вы )?"
                           r"(?:делаешь|делаете)|куда (?:ты |вы )?(?:идешь|идете)|какие планы|"
                           r"что (?:у (?:тебя|вас) )?нового|how are you|what are you (?:doing|up to))")),
    ("invite_order", re.compile(r"(?:можешь |можете )?(?:(?:выполни(?:те|ть|шь)?|возьми(?:те)?|"
                               r"сделай(?:те)?|сделать|возьмешь) (?:свой )?(?:полевой )?заказ|"
                               r"помоги(?:те)? с заказ(?:ом|ами))|(?:please )?(?:do|finish) (?:your|a) (?:field )?order")),
    ("open_floor", re.compile(r"(?:(?:ну|ребята|народ|друзья|всем привет)[,!]? )?(?:давай(?:те)? (?:начнем )?(?:уже )?(?:обсуждать|обсудим|поговорим|"
                              r"обсудим,? кто (?:что )?(?:видел|заметил)|обсудим,? что (?:произошло|случилось)|"
                              r"обсудим это|обсудим улики|делиться версиями)|обсудим|начнем обсуждение|"
                              r"поговорим|давайте по очереди)|let['’]s (?:talk|discuss(?: this)?|compare notes)")),
    ("room_opinion", re.compile(r"(?:(?:а|ну|так|ребята?|народ|друзья|всем привет|привет)[,!]? )?(?:(?:что|че) (?:вы |все )?"
                                r"(?:думаете|скажете|считаете)|кто что думает|как думаете|кто виноват|"
                                rf"{_ONE_OPINION}|(?:ваши|какие(?: есть)?) {_IDEAS}|кого (?:вы )?подозреваете|"
                                rf"есть (?:у кого(?:-нибудь)? )?(?:какие(?:-нибудь)? )?(?:{_IDEAS}|подозрения))"
                                r"|what do you(?: all| guys)? think|any (?:thoughts|ideas|suspects)")),
    ("break_silence", re.compile(r"(?:(?:ну|ребята?|народ),? )?(?:(?:почему|что|чего|чо|че) "
                                 r"(?:(?:вы |мы )?все |вы |мы |так )?(?:молчите|молчат|молчим|тихо|притихли)(?: все)?"
                                 r"|(?:вы|все) (?:почему|че|чего|что) (?:все )?(?:молчите|молчат|притихли)"
                                 r"|почему никто не (?:говорит|пишет|отвечает)|кто-нибудь (?:здесь|тут)(?: есть)?"
                                 r"|(?:вы|все) (?:тут|здесь)|ау,? есть кто"
                                 r"|ау|есть кто (?:тут|живой)|скажите (?:хоть )?что-нибудь)"
                                 r"|why is everyone (?:so )?(?:silent|quiet)|anyone here")),
    ("ask", re.compile(r"кто (?:снял|взял|забрал) руну|кто был у алтар(?:я|ей)|"
                       r"кто что видел|кто видел (?:зверя|волка|руну)|who took the rune|"
                       r"who saw the (?:wolf|beast)|did anyone see anything")),
    ("challenge", re.compile(r"кто еще это видел|откуда ты (?:это )?знаешь|почему ты так думаешь|"
                             r"how do you know|who else saw it|why do you think so")),
    ("stay", re.compile(r"(?:давай )?(?:пойдем|идем|держимся) вместе|stay with me|let's stick together")),
    ("invite_watch", re.compile(r"проверишь алтар(?:и|ь)|присмотришь за рунами|can you watch the runes")),
    ("invite_kit", re.compile(r"принесешь повязку|сходишь за повязкой|can you bring a bandage")),
    ("invite_bell", re.compile(r"созовешь сход|ударишь в колокол|can you ring the bell")),
)
_NAME = r"(?P<who>[\w-]+(?: [\w-]+){0,3}(?: · [0-9]{1,10})?)"
QUESTIONS = {
    "ask_basis": ("{who}, почему ты так думаешь?", "{who}, а почему?", "{who}, почему?"),
    "ask_opinion": ("{who}, кого ты подозреваешь?", "{who}, ты кого подозреваешь?",
                    "{who}, есть у тебя подозрения?"),
}
_HANDLE = re.compile(_NAME)
_QUESTIONS = (
    ("ask_where", re.compile(_WHERE)),
    ("ask", re.compile(r"что (?:ты )?(?:видел|заметил)а?|ты что(?:-нибудь)? (?:видел|заметил)а?|"
                       r"(?:ты )?видела?,? кто (?:взял|забрал|брал|снял) руну|"
                       r"what did you see|did you see anything")),
    ("challenge", re.compile(r"откуда ты (?:это )?знаешь|ты сам(?:а)? (?:это )?видел(?:а)?|"
                             r"how do you know|did you see it yourself")),
    ("ask_opinion", re.compile(r"кого (?:ты )?подозреваешь|ты кого подозреваешь|есть (?:у тебя )?подозрения|"
                               rf"(?:а |ну )?{_ONE_OPINION}|who do you suspect")),
    ("ask_basis", re.compile(r"(?:а )?почему(?: ты так думаешь)?|с чего ты взял[а]?|why(?: do you think so)?")),
)
_SAW = r"я видел[а]?,? как "
_SUSPECT = re.compile(r"(?:я )?(?:подозреваю|обвиняю)[:,]? " + _NAME)
_CLAIMS = (
    ("report", re.compile(_SAW + _NAME + r" (?:снял|взял|забрал)а? руну")),
    ("report", re.compile(r"i saw " + _NAME + r" take (?:a|the) rune")),
    ("change", re.compile(_SAW + _NAME + r" (?:превратился|превратилась) в (?:зверя|волка)")),
    ("change", re.compile(r"i saw " + _NAME + r" turn into a (?:beast|wolf)")),
    ("mirror", re.compile(r"зеркало показало[, ]+" + _NAME + r" с меткой")),
    ("mirror", re.compile(r"my mirror showed " + _NAME + r" is marked")),
    ("alibi", re.compile(r"зеркало показало[, ]+" + _NAME + r" без метки")),
    ("alibi", re.compile(r"my mirror cleared " + _NAME)),
    # An opinion has a target, but is neither a sighting nor a cast vote.
    ("accuse", re.compile(r"(?:(?:я )?думаю|(?:мне )?кажется),? (?:что )?" + _NAME
                          + r" (?:[—-] )?(?:зверь|волк|вампир)")),
    ("accuse", re.compile(r"i suspect " + _NAME)),
    ("accuse", re.compile(r"i think (?:that )?" + _NAME + r" is (?:a|the) (?:wolf|beast)")),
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


def _addressed_question(key, lexicon):
    # Test every visible name boundary. Without a comma, "Лев ты кого
    # подозреваешь?" can address either Лев or a player named Лев Ты.
    if not key.endswith("?"):
        return None
    match = None
    for name, who in getattr(lexicon, "names", {}).items():
        if not key.startswith(name) or not _HANDLE.fullmatch(name):
            continue
        tail = key[len(name):-1]
        if not tail.startswith((", ", " ")):
            continue
        question = tail[2:] if tail.startswith(",") else tail[1:]
        for intent, pattern in _QUESTIONS:
            if pattern.fullmatch(question):
                if not who or match is not None:
                    return Statement("unknown")
                match = Statement(intent, who)
    return match


def interpret(words, lexicon):
    if not 1 <= len(words) <= MEETING_LETTERS or not printable(words):
        return Statement("unknown")
    key = normalize(words)
    note = lexicon.get(key)
    if note:
        return note
    # A vocative selects a respondent. It never changes the delivery channel
    # or turns the named player into a suspect.
    if question := _addressed_question(key, lexicon):
        return question
    short = key.rstrip("!?. …")
    for intent, pattern in _SHORT:
        if pattern.fullmatch(short):
            return Statement(intent)
    if match := _GO.fullmatch(short):
        place = match["destination"] or match["english"]
        return Statement("invite_meet", place=_DESTINATIONS.get(place, place))
    if _MEET.match(short):
        stem, place = split_landmark(short)
        if place and _MEET.fullmatch(stem):
            return Statement("invite_meet", place=place)
    if "?" in key:
        return Statement("unknown")
    if _DENIAL.fullmatch(short):
        return Statement("deny")
    if {"не", "нет", "not", "no"} & set(key.split()):
        return Statement("unknown")
    # Case forms are limited to these two explicit opinions. Never apply
    # them to witness statements, claims about a mirror, or a ballot.
    if match := _SUSPECT.fullmatch(short):
        subject = getattr(lexicon, "accusative", {}).get(match["who"], 0)
        return Statement("accuse", subject) if subject else Statement("unknown")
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
        if self.statement.intent in QUESTIONS and (self.voice != "council" or self.target):
            raise ValueError("A public follow-up needs the council floor")
        text = phrase(self.statement, names, variation)
        return Utterance(voice=self.voice, target=self.target or None, text=text).model_dump(exclude_none=True)

    def speak(self, names, seat, day, calls=0, *, informal=False):
        note = self.statement
        if note.intent in QUESTIONS:
            return self.render(names, seat + day)
        slot = public_form(note.intent, seat, day, self.voice == "council", calls)
        form = (OPINION if self.voice == "council" and note.intent == "accuse" and informal
                else SPOKEN[note.intent][slot])
        text = _fill(form, note, names)
        if note.subject:
            name = normalize(names[note.subject])
            if not name or sum(normalize(value) == name for value in names.values()) != 1:
                raise ValueError("Ambiguous name in testimony")
        return Utterance(voice=self.voice, target=self.target or None, text=text).model_dump(exclude_none=True)
