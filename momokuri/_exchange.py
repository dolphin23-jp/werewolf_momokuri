"""Public conversational context. No private cards, planned actions or text mining."""

from .events import Dialogue, DialogueKind as K, Phase, Speech, View
from .rebuttal import speeches
from .roles import Role
from .positions import positions
from .version import coordinated

QUESTIONS = {K.ASK, K.WHY, K.OPINION, K.BALLOT}
POWERS = {
    K.DIVINE: (Role.SEER, "占って"),
    K.GUARD: (Role.HUNTER, "護衛して"),
    K.REVIVE: (Role.MAGICIAN, "蘇生して"),
}
REQUESTS = {K.VOTE, K.PP, *POWERS}
REPLIES = {K.AGREE, K.DISSENT, K.ANSWER, K.REFUSE, K.COUNTER}
OPINIONS = {K.SUSPECT, K.SUPPORT}


def pending(view: View) -> tuple[tuple[int, Speech], ...]:
    """Direct requests awaiting this seat's answer today, newest first."""
    if view.phase is not Phase.DAY or view.seat not in view.alive:
        return ()
    today = speeches(view.events, view.day)
    done = {e.dialogue.reply_to for e in today if e.dialogue and e.actor == view.seat}
    return tuple((i, e) for i, e in reversed(list(enumerate(today, 1)))
                 if i not in done and e.dialogue and e.dialogue.to == view.seat
                 and e.dialogue.kind in QUESTIONS | REQUESTS)


def reply(number, speech, kind, target=None):
    if kind in (K.AGREE, K.DISSENT):
        target = speech.dialogue.target
    return Dialogue(kind, speech.actor, target, number)


def _compatible(request, kind, target):
    if kind is K.REFUSE:
        return target is None
    if kind in OPINIONS:
        return request.kind is K.OPINION and request.target == target
    if kind is K.ANSWER:
        return request.kind in QUESTIONS and (request.kind not in (K.OPINION, K.BALLOT) or target is None)
    if kind is K.COUNTER:
        return request.kind in (K.VOTE, K.PP) and target != request.target
    return kind in (K.AGREE, K.DISSENT) and request.kind in REQUESTS


def latest_reply(view, kind, target=None, number=None):
    for n, speech in pending(view):
        if (number is None or n == number) and _compatible(speech.dialogue, kind, target):
            return reply(n, speech, kind, target)
    raise ValueError("対応する未回答の質問や依頼がありません。")


def latest_proposal(view, actor):
    if coordinated.get():
        call = positions(view.events, view.day).get(actor)
        return call.nomination if call else None
    return next((e.nomination for e in reversed(speeches(view.events, view.day))
                 if e.actor == actor and e.nomination is not None), None)


def stances(events, day):
    """Latest explicit opinion per speaker and subject. Positive means suspicion."""
    result = {}
    for e in events:
        if not isinstance(e, Speech) or e.day != day:
            continue
        if e.claim and e.claim.retract:
            # An endorsement of the old story cannot follow a new claim.
            result = {pair: value for pair, value in result.items() if pair[1] != e.actor}
        if e.dialogue and e.dialogue.kind in OPINIONS:
            result[e.actor, e.dialogue.target] = 1 if e.dialogue.kind is K.SUSPECT else -1
        if e.dialogue and e.dialogue.kind is K.FOX and e.nomination is None:
            result[e.actor, e.dialogue.target] = 1
        if e.nomination is not None:
            result.pop((e.actor, e.nomination), None)
    return result
