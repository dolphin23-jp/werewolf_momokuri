"""Link a public reply to the exact accusation and the evidence available then."""

from .claims import NAMES, records
from .events import Ballot, Dawn, Phase, ReasonKind, Rebuttal, RebuttalKind as Kind, Speech, View
from .roles import Role
from .votes import pivotal


def speeches(events, day: int) -> list[Speech]:
    return [e for e in events if isinstance(e, Speech) and e.day == day]


def _reading(ledger, role, target, black, *, night=None):
    """A cited witness must have an unambiguous active result on this seat."""
    for author, history in ledger.items():
        verdicts = {c.is_wolf for c in history if c.role is role and c.target == target}
        if verdicts == {black} and (night is None or any(
                c.target == target and c.night == night for c in history)):
            yield author


def unbroken(events, source, role):
    return not any(isinstance(e, Speech) and e.actor == source and e.claim
                   and (e.claim.retract or e.claim.role is not role) for e in events)


def can_endorse(variant, ledger, actor, source):
    """A speaker's own active cover must allow the reported result."""
    own, cited = ledger.get(actor, ()), ledger[source]
    role = cited[0].role
    if own and own[0].role is role and not (role is Role.SEER and variant == "A"):
        return False
    if any(c.target == actor and c.is_wolf for c in cited):
        return False
    if any(c.target == source and c.is_wolf for c in own):
        return False
    return not any(a.target == b.target and a.is_wolf != b.is_wolf
                   for a in own if a.is_wolf is not None for b in cited if b.is_wolf is not None)


def _vote_reply(view, number, reason):
    """Distinguish the facts of a later ballot from reasons available at the first."""
    actor, target, other = reason.actor, reason.target, reason.other
    ballots = [e for e in view.events if isinstance(e, Ballot) and e.day == reason.day]
    if reason.kind is ReasonKind.RESCUE:
        for b in ballots:
            if b.round < reason.round and dict(b.votes).get(actor) == target:
                return (Rebuttal(number, Kind.EARLIER, round=b.round),
                        f"席{target}には第{b.round}回でも入れたよ。"
                        f"もともと疑っていた相手に戻しただけで、席{other}をかばったわけじゃない。")
        return (Rebuttal(number, Kind.BREAK_TIE),
                f"席{other}と席{target}が並んだから、決着をつけたくて席{target}に変えたよ。"
                f"席{other}をかばうためじゃない。")
    if reason.kind is ReasonKind.WHITE_VOTE:
        helper = "狂人かスパイ" if view.variant == "F" else "狂人"
        return (Rebuttal(number, Kind.NON_WOLF),
                f"席{target}に○を出したのは確かだよ。{helper}だって○は出る。"
                "狼の味方を疑って投票したんだ。")
    for b in ballots[1:]:
        if dict(b.votes).get(actor) == other:
            return (Rebuttal(number, Kind.RETURN, round=b.round),
                    f"初回は席{target}だけど、第{b.round}回は提案どおり席{other}に入れたよ。"
                    f"席{other}をかばうつもりはなかったよ。")

    if target == 0 and view.variant != "B" and any(
            isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing for e in view.events):
        return (Rebuttal(number, Kind.OPENING_FOX),
                f"席{other}より先に狐を吊りたかったんだ。初夜に噛まれた席0が生きていたよね。")

    # A new accusation today cannot explain a previous day's vote.
    reveal = view.events.index(ballots[0])
    before = records(view.events[:reveal])
    now = records(view.events)
    for source in _reading(before, Role.SEER, target, True):
        if (source != actor and source in _reading(now, Role.SEER, target, True)
                and can_endorse(view.variant, before, actor, source)
                and unbroken(view.events[reveal:], source, Role.SEER)):
            return (Rebuttal(number, Kind.FOLLOW_BLACK, source),
                    f"あの日は席{source}が席{target}に●を出してたよ。"
                    f"席{other}を推したけど、投票ではその●を優先したんだ。")
    if reason.kind is ReasonKind.BLACK_DODGE and view.variant != "B" and reason.day >= 3:
        return (Rebuttal(number, Kind.LAST_WOLF),
                f"席{other}が最後の狼なら、狐が残っていると村は負けるよ。"
                f"だから狐を警戒して席{target}を先に吊りたかったんだ。")
    if target in before:
        role = before[target][0].role
        capacity = {Role.SEER: 2 if view.variant == "A" else 1,
                    Role.MEDIUM: 0 if view.variant == "A" else 1}.get(role)
        declared = sum(history[0].role is role for history in before.values())
        if (capacity is not None and declared > capacity
                and unbroken(view.events[reveal:], target, role)):
            return (Rebuttal(number, Kind.CONTESTED, target),
                    f"あの日は{NAMES[role]}が{capacity}人の村で{declared}人も名乗ってたよ。"
                    f"席{other}より先に、騙りに見えた席{target}を吊りたかったんだ。")
    # A change of heart supplies no independent evidence in either direction.
    if pivotal(reason, ballots):
        text = (f"席{other}を推して、席{target}に入れたのは認めるよ。"
                "でも開票前に自分の一票で結果が変わるとは分からないよ。")
    else:
        text = (f"席{other}を疑っていたのは本当だよ。"
                f"ただ、あの時は席{target}を先に吊りたいと考え直したんだ。")
    return Rebuttal(number, Kind.CHANGE), text


def _witness_reply(view, number, actor, ledger, cited_whites):
    for source in _reading(ledger, Role.SEER, actor, False):
        if source in cited_whites or not can_endorse(view.variant, ledger, actor, source):
            continue
        return (Rebuttal(number, Kind.WHITE_REPORT, source),
                f"私には席{source}が○を出してるよ。私を狼だと思うなら、"
                f"席{source}の占いをどう見ているのか聞かせて。")
    for b in view.events:
        if (not isinstance(b, Ballot) or b.day != view.day - 1 or b.executed is None
                or dict(b.votes).get(actor) != b.executed):
            continue
        for source in _reading(ledger, Role.MEDIUM, b.executed, True, night=b.day):
            if source != actor and can_endorse(view.variant, ledger, actor, source):
                return (Rebuttal(number, Kind.MEDIUM_REPORT, source),
                        f"昨日、席{b.executed}を吊ったときの私の票も見て。"
                        f"席{source}の霊能結果が本当なら、私は狼に入れてるよ。")
    return None


def replies(view: View, actor: int) -> dict[Rebuttal, str]:
    """Public options for the controller and AI. No card, order or pending vote."""
    today = speeches(view.events, view.day)
    answered = set()
    cited_whites = set()
    answered_general = False
    for i, event in enumerate(view.events):
        if isinstance(event, Speech) and event.actor == actor and event.rebuttal:
            if event.rebuttal.kind is Kind.WHITE_REPORT:
                cited_whites.add(event.rebuttal.source)
            original = speeches(view.events[:i], event.day)[event.rebuttal.reply_to - 1]
            if original.reason:
                answered.add(original.reason)
            elif event.day == view.day:
                answered_general = True
    options = {}
    ledger = records(view.events)
    for number, e in enumerate(today, 1):
        if e.reason and e.reason.actor == actor and e.reason not in answered:
            reply, text = _vote_reply(view, number, e.reason)
            options[reply] = f"席{e.actor}、" + text
    if not answered_general:
        for number, e in enumerate(today, 1):
            if e.reason:
                continue
            black = (e.claim and e.claim.role is Role.SEER and e.claim.target == actor
                     and e.claim.is_wolf and unbroken(today[number:], e.actor, Role.SEER))
            if black or e.nomination == actor:
                witness = _witness_reply(view, number, actor, ledger, cited_whites)
                if witness:
                    reply, text = witness
                    options[reply] = f"席{e.actor}、" + text
    return options


def propose_rebuttal(view: View) -> Rebuttal | None:
    """Answer a cited ballot first, or a direct accusation with a public witness."""
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    if view.phase is not Phase.DAY or view.seat not in view.alive:
        return None
    return next(iter(replies(view, view.seat)), None)
