"""One interpretation of public voting language, shared by listeners and actors."""
from .events import DialogueKind as K, Speech
from .version import audited


def indirect(event):
    return bool(event.dialogue and event.dialogue.kind in (K.VOTE, K.ANSWER))


def pledge(event: Speech) -> bool:
    """A question, vote request, casual suspicion or ability agreement binds no vote."""
    if event.nomination is None or event.reason or event.cites:
        return False
    if event.dialogue:
        return event.dialogue.kind in (K.AGREE, K.NOMINATE, K.FOLLOW, K.COUNTER, K.FOX, K.PP)
    return any(word in event.text for word in (
        "吊りたい", "投票したい", "入れたい", "票を合わせ", "吊ろう", "投票する", "に入れる"))


def positions(events, day):
    """One latest position per speaker. A replacement does not add a second voice."""
    calls = {}
    for e in events:
        if not isinstance(e, Speech) or e.day != day or e.nomination is None:
            continue
        if audited.get() and indirect(e) and e.actor in calls and pledge(calls[e.actor]):
            continue
        calls[e.actor] = e
    return calls
