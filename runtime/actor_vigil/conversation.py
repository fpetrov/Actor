"""Replies to addressed questions, scoped to what this agent heard or saw."""
from .dialogue import Proposal, SIGHT_CLAIM, Statement

QUESTIONS = {"ask_company", "ask_confirm"}
LOCAL_VOICES = ("aside", "whisper", "talk")


def _answer(book, question, public):
    peer = question.note.peer
    if question.intent == "ask_confirm" and public:
        claim = next((line for line in reversed(book.public_accounts)
                      if line.day == book.day and line.number < question.number
                      and line.mode == "council" and not line.target
                      and (line.speaker == peer if peer else line.speaker == book.me)
                      and (line.note.first_hand or line.intent == "defend")), None)
        if claim and claim.note.first_hand:
            # Only the respondent's own observation can corroborate a report.
            if SIGHT_CLAIM.get(book.direct.get(claim.subject)) == claim.intent:
                return Statement("confirm_event")
            return Statement("confirm_unknown")
        if claim and not peer:
            peer = claim.subject
    if not peer and public:
        # Look back to an explicit public commitment made by this speaker.
        peer = next((line.subject for line in reversed(book.public_accounts)
                     if line.day == book.day and line.number < question.number
                     and line.mode == "council" and not line.target
                     and line.speaker == book.me and line.intent == "defend"), 0)
    if peer not in book.others:
        return Statement("clarify_company")
    period = question.note.period
    if period != "day" and any((day, "night", peer) in book.encounters for day in (book.day, book.day - 1)):
        return Statement("company_night")
    if period != "night" and (book.day, "day", peer) in book.encounters:
        return Statement("company_day")
    return Statement("company_unknown")


def reply(book, view, now):
    public = view.phase == "discussion"
    seated = {s.person_ref for s in view.council.seats}
    nearby = {p.ref: p for p in view.nearby.people if p.addressable}
    for question in reversed(book.turns):
        if (question.day != book.day or question.intent not in QUESTIONS
                or question.speaker not in book.others or question.number in book.replied
                or not 0 <= now - question.when <= 12):
            continue
        if public:
            if (question.mode == "council" and not question.target
                    and question.speaker in seated and question.subject == book.me):
                return Proposal(_answer(book, question, True), "council", reply=question.number)
            continue
        if (question.mode not in (*LOCAL_VOICES, "call") or question.speaker not in nearby
                or question.target not in (0, book.me) or question.subject not in (0, book.me)
                or book.me not in (question.target, question.subject)):
            continue
        # A reply may keep or narrow the audience of a private message.
        modes = LOCAL_VOICES[:LOCAL_VOICES.index(question.mode)+1] if question.mode in LOCAL_VOICES else (*LOCAL_VOICES, "call")
        available = view.watch.earshot.available
        mode = next((m for m in reversed(modes)
                     if m in available and m in nearby[question.speaker].addressable), "")
        if mode:
            return Proposal(_answer(book, question, False), mode, question.speaker, question.number)
    return None
