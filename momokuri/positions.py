"""One interpretation of public voting language, shared by listeners and actors."""
from .events import DialogueKind as K, Speech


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
    return {e.actor: e for e in events if isinstance(e, Speech) and e.day == day
            and e.nomination is not None}
