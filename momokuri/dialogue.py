"""Optional interactive discussion. Only public speech enters the shared log."""

from collections import Counter
from dataclasses import replace
from random import Random

from ._exchange import (
    OPINIONS, POWERS, QUESTIONS, REPLIES, latest_proposal, latest_reply, pending, reply, stances,
)
from ._japanese import parse_dialogue
from ._council import council, active
from .claims import active_claims, black_reports, records
from .positions import ledger, positions
from .version import skeptical, deliberating, coordinated, audited, advanced, integrated, legacy, modern
from .ballot import VILLAGE, guide, shortlist, rationale
from .events import Ability, Ballot, Dawn, Dialogue, DialogueKind, Phase, Speech, View
from .game import Game
from .inference import infer
from .rebuttal import speeches
from .roles import Role
from .talk import propose_plan

K = DialogueKind


def _available(view, kind, target):
    if kind is K.REVIVE:
        return view.variant == "C" and view.day >= 3 and target not in view.alive
    return target in view.alive and not (kind is K.GUARD and view.variant == "B")


def _reason(view, actor, target):
    # Never quote a private reading, attack, vote, probability or planner motive.
    if target == 0 and view.variant != "B" and any(
            isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing for e in view.events):
        return "初夜は護衛できないのに、襲撃先の席0が生きてたよね。狐を疑ってる。"
    if deliberating.get():
        from .deliberation import citation
        if detail := citation(view, target):
            return detail
    witnesses = black_reports(view.events).get(target, set())
    if actor in witnesses:
        return f"占いで席{target}に●を出したからだよ。"
    if witnesses:
        return f"席{min(witnesses)}の席{target}への●が気になる。"
    if any(e.actor == target and e.nomination == actor for e in speeches(view.events, view.day)):
        return f"席{target}が私を吊り候補にした理由に納得できないんだ。"
    wary = [i for (i, subject), sign in stances(view.events, view.day).items()
            if subject == target and sign > 0 and i != actor]
    if wary:
        return f"席{wary[-1]}も席{target}を気にしてたよね。本人の話も聞いてみたい。"
    if modern.get():
        return rationale(view, target)
    return f"まだ決め手はないよ。席{target}の考えをもう少し聞きたいな。"


def _opinion_text(view, kind, target):
    if kind is K.SUSPECT:
        return f"席{target}のことは少し疑ってる。" + _reason(view, view.seat, target)
    lead = f"席{target}の話はひとまず信じているよ。"
    for source, history in records(view.events).items():
        if any(c.role is Role.SEER and c.target == target and c.is_wolf is False for c in history):
            return lead + f"席{source}から○が出ているし、ほかの人を先に見たい。"
    return lead + "今すぐ吊り候補にはしたくないな。"


def _objection(view, request, target):
    actor = view.seat
    if request in POWERS:
        prior = _commitments(view, request)
        if actor in prior and prior[actor] != target:
            return f"先に席{prior[actor]}の件を引き受けたよ。"
        if request is K.DIVINE:
            if any(c.target == target and c.role is Role.SEER for c in records(view.events).get(actor, ())):
                return f"席{target}はもう占ったと報告したよ。"
            if target in prior.values():
                return f"席{target}はほかの人が占う予定だよ。占い先を分けたい。"
        return "今夜の能力の使い方はもう少し考えたい。"
    previous = latest_proposal(view, actor)
    if previous is not None and previous != target:
        return f"今日は席{previous}を推しているから。"
    if request is K.PP:
        return "今は票を合わせる気はないよ。"
    return f"席{target}を吊る理由をもう少し聞きたい。"


def _render(view, msg):
    """Validate even hand-built dialogue against public facts before changing state."""
    kind, to, target, number = msg.kind, msg.to, msg.target, msg.reply_to
    actor = view.seat
    if not isinstance(kind, K) or any(type(i) is not int or i not in range(10)
                                     for i in (to, target) if i is not None):
        raise ValueError("席番号は0から9で指定してください。")
    if to is not None and (to == actor or to not in view.alive):
        raise ValueError("相手はほかの生存者を選んでください。")
    if kind is K.WITHDRAW:
        if (not coordinated.get() or any(x is not None for x in (to, target, number))
                or actor not in dict(ledger(view.events, view.day).votes)):
            raise ValueError("撤回できる投票宣言がありません。")
        return "投票宣言を撤回します。", None
    if kind in REPLIES or (kind in OPINIONS and number is not None):
        source = dict(pending(view)).get(number) if type(number) is int else None
        if source is None or msg != latest_reply(view, kind, target, number):
            raise ValueError("この発言には返信できません。")
        request = source.dialogue.kind
        lead = f"席{to}、"
        if kind in OPINIONS:
            return lead + _opinion_text(view, kind, target), None
        if kind is K.ANSWER:
            if target is None:
                if deliberating.get() and request is K.WHY:
                    from .deliberation import explain
                    if detail := explain(view, actor):
                        return lead + detail, None
                if request is K.BALLOT:
                    return lead + _ballot_answer(view, source.dialogue.target), None
                if request is K.OPINION:
                    return lead + f"席{source.dialogue.target}については判断を保留したい。", None
                if modern.get() and request is K.ASK and not any(
                        e.claim or e.nomination is not None for e in speeches(view.events, view.day)):
                    return lead + "今はまだ横並びだよ。まず占いの報告を聞いて、判定が割れるか確かめたい。", None
                return lead + "まだ一人に絞れないな。占いの報告とみんなの意見を聞いて決めたい。", None
            if target not in view.alive or target == actor:
                raise ValueError("疑う相手はほかの生存者を選んでください。")
            return lead + f"今は席{target}を疑ってる。" + _reason(view, actor, target), target
        if kind is K.REFUSE:
            if target is not None:
                raise ValueError("回答拒否では対象を指定できません。")
            return lead + "今は答えを伏せておくよ。", None
        if kind is K.DISSENT:
            if skeptical.get() and request is K.VOTE:
                from .motivation import request_concern
                if doubt := request_concern(view.events, view.day, to, target):
                    return lead + "今は票を合わせないよ。" + doubt, None
            return lead + "その案には反対だよ。" + _objection(view, request, target), None
        if kind is K.COUNTER:
            if target not in view.alive or target == actor:
                raise ValueError("対案はほかの生存者を指定してください。")
            suggestion = f"その案には反対。代わりに席{target}を吊りたい。"
            return lead + suggestion + _reason(view, actor, target), target
        if request in POWERS:
            verb = {K.DIVINE: "占う", K.GUARD: "護衛する", K.REVIVE: "蘇生してみる"}[request]
            return lead + f"賛成。今夜は席{target}を{verb}よ。", None
        agreement = lead + f"賛成。私も席{target}に入れたい。"
        if target in black_reports(view.events):
            agreement += _reason(view, actor, target)
        return agreement, target

    if kind in OPINIONS:
        if to is not None or target not in view.alive or target == actor:
            raise ValueError("ほかの生存者に対する意見を指定してください。")
        return _opinion_text(view, kind, target), None
    if number is not None or (to is None and kind not in (K.NOMINATE, K.FOX, K.PP)):
        raise ValueError("発言の宛先が正しくありません。")
    if kind is K.BALLOT:
        if view.day < 3:
            raise ValueError("前日の投票がまだありません。")
        return f"席{to}、昨日の投票理由は？", None
    if kind is K.OPINION:
        if target not in view.alive or target == to:
            raise ValueError("質問相手とは別の生存者を選んでください。")
        return f"席{to}、席{target}をどう思う？", None
    if kind in QUESTIONS:
        if target is not None:
            raise ValueError("質問の対象は一人だけです。")
        return f"席{to}、" + ("誰を疑ってる？" if kind is K.ASK else "その理由を聞かせて？"), None
    if target is None or not _available(view, kind, target) or target == to:
        raise ValueError("この提案ではその対象を選べません。")
    if kind in POWERS:
        return f"席{to}、今夜は席{target}を{POWERS[kind][1]}くれない？", None
    if actor == target or (kind in (K.NOMINATE, K.FOX) and to is not None):
        raise ValueError("ほかの生存者を吊り候補に選んでください。")
    if kind is K.FOLLOW:
        if latest_proposal(view, to) != target:
            raise ValueError("現在の提案先を確認してください。")
        return f"席{to}の提案に賛成。私も席{target}を推すよ。", target
    if kind is K.PP:
        lead = f"席{to}、" if to is not None else "狼陣営のみんな、"
        return lead + f"PPを狙おう。席{target}に票を合わせて！", target
    if kind is K.VOTE:
        return f"席{to}、席{target}に投票してくれない？", target
    if kind is K.FOX:
        return f"席{target}が狐だと思う。今日はここを吊りたい。", target
    return f"今日は席{target}を吊りたい。", target


def converse(game: Game, actor: int, message: str | Dialogue) -> None:
    """One speech, with normal clock cost. Text outside the grammar stays free speech."""
    view = game.view(actor)
    if view.phase is not Phase.DAY or actor not in view.alive:
        raise ValueError("昼の生存者だけが発言できます。")
    raw = message if isinstance(message, str) else None
    if raw is not None:
        message = parse_dialogue(view, raw)
        if message is None:
            game.speak(actor, raw)
            return
    if not isinstance(message, Dialogue):
        raise ValueError("発言の形式を確認してください。")
    text, nomination = _render(view, message)
    # The AI's explicit fox-and-vote line includes a nomination. A human
    # reporting only a fox suspicion has not made that second statement.
    if audited.get() and raw is not None and message.kind is K.FOX:
        nomination = None
    trust = None
    if message.kind is K.SUPPORT and message.target in active_claims(view.events):
        trust = message.target
    game._say(actor, raw or text, nomination=nomination, trust=trust, dialogue=message)


def requested_target(view: View, ability: Ability) -> int | None:
    """Last publicly accepted request for this night, if still legal and applicable."""
    if view.phase is not Phase.NIGHT or view.seat not in view.alive:
        return None
    kind = {Ability.DIVINE: K.DIVINE, Ability.GUARD: K.GUARD, Ability.REVIVE: K.REVIVE}.get(ability)
    if kind is None or dict(view.known_roles).get(view.seat) is not POWERS[kind][0]:
        return None
    if coordinated.get():
        return _commitments(view, kind).get(view.seat)
    today = speeches(view.events, view.day)
    for i in range(len(today) - 1, -1, -1):
        e = today[i]
        if e.actor != view.seat:
            continue
        if e.claim and (e.claim.retract or e.claim.role is not POWERS[kind][0]):
            break
        msg = e.dialogue
        if msg and msg.kind is K.AGREE and today[msg.reply_to - 1].dialogue.kind is kind:
            return msg.target if _available(view, kind, msg.target) else None
    return None


def _opinion(view, target, choices):
    """A casual question is no reason to reveal a private reading or a partner."""
    if choices.get(view.seat) == target:
        return K.SUSPECT
    reported = {c.is_wolf for c in records(view.events).get(view.seat, ())
                if c.role is Role.SEER and c.target == target}
    if len(reported) == 1:
        return K.SUSPECT if True in reported else K.SUPPORT
    public = replace(view, seat=None, private=(), vote_memory=(), known_roles=(), own_vote=None, requested_silence=False)
    risk = infer(public).hostility(target)
    if not legacy.get():
        # A bluff or trap can be tested without making a new voting commitment.
        if choices.get(target) == view.seat and view.seat in (2, 9) and risk >= .4:
            return K.SUSPECT
        if view.seat in (1, 3) and .1 < risk < .7:
            return K.ANSWER
    if risk >= 0.60:
        return K.SUSPECT
    if risk <= 0.20:
        return K.SUPPORT
    return K.ANSWER


def _outside_opinions(view, target, requester, choices):
    """One small nudge per independent speaker. Do not count a repeated black or proposal."""
    reports = records(view.events)
    votes = 0
    for (speaker, seat), sign in stances(view.events, view.day).items():
        if seat != target or speaker in (requester, view.seat) or choices.get(speaker) == target:
            continue
        if any(c.target == target for c in reports.get(speaker, ())):
            continue
        if skeptical.get():
            from .motivation import read
            r = read(view.events, view.day, speaker)
            if r and r.conflict:
                continue
        votes += sign
    return 0.06 * max(-2, min(2, votes))


def _respond(view, number, speech, choices):
    """Choose a reply from the listener's own view, never their unsealed vote."""
    msg = speech.dialogue
    actor, target = view.seat, msg.target
    if msg.kind is K.BALLOT:
        return reply(number, speech, K.ANSWER)
    if msg.kind is K.OPINION:
        answer = _opinion(view, target, choices)
        return reply(number, speech, answer, target if answer in OPINIONS else None)
    if msg.kind in QUESTIONS:
        candidate = choices.get(actor)
        if candidate is None and msg.kind is K.ASK:
            plan = propose_plan(view)
            if plan is not None:
                candidate = plan.target
        if candidate is None and modern.get() and msg.kind is K.ASK:
            candidate = shortlist(view, infer(view))
        if deliberating.get() and msg.kind is K.WHY:
            from .deliberation import latest
            case = latest(view.events, view.day).get(actor)
            if case and (candidate is None or candidate == case[1].argument.target):
                return reply(number, speech, K.ANSWER)
        if candidate is None and msg.kind is K.WHY:
            return reply(number, speech, K.REFUSE)
        return reply(number, speech, K.ANSWER, candidate)

    if msg.kind in POWERS:
        if active_claims(view.events).get(actor) is not POWERS[msg.kind][0]:
            # Every undeclared seat, including the actual power, can keep quiet.
            return reply(number, speech, K.REFUSE)
        history = records(view.events).get(actor, ())
        prior = _commitments(view, msg.kind)
        joint = council(view)
        if joint and msg.kind is K.GUARD:
            agree = dict(joint.guards).get(actor) == target
        elif integrated.get() and joint and msg.kind is K.DIVINE and actor in dict(joint.inspections):
            agree = dict(joint.inspections)[actor] == target
        elif integrated.get() and joint and msg.kind is K.DIVINE and joint.scan and joint.scan[0] == actor:
            agree = joint.scan[1] == target
        elif joint and msg.kind is K.DIVINE and joint.testers:
            agree = actor in joint.testers and target == 0
        elif actor in prior:
            agree = prior[actor] == target
        elif msg.kind is K.DIVINE:
            agree = target not in prior.values() and all(c.target != target for c in history)
        else:
            agree = infer(view).hostility(target) < 0.35
    else:
        role = dict(view.known_roles)[actor]
        pack = {i for i, card in view.known_roles if card is Role.WOLF}
        advice = (guide(view, infer(view)) if integrated.get() and role in VILLAGE
                  and msg.kind is K.VOTE else None)
        if msg.kind is K.PP:
            agree = (role in (Role.WOLF, Role.MADMAN) and target not in pack
                     and len(view.alive) <= 5 and (speech.actor in pack or
                     infer(view).probability({speech.actor: Role.WOLF if role is Role.MADMAN
                                              else Role.MADMAN}) >= 0.35))
        elif advice and not advice.accepts(target):
            # Counter only from a published result. A private discovery can
            # veto assent but must not be rendered as a public accusation.
            alternative = choices.get(actor)
            if (alternative is not None and advice.accepts(alternative)
                    and actor in black_reports(view.events).get(alternative, ())
                    and infer(view).execution_risks()[alternative].fox_win < .30):
                return reply(number, speech, K.COUNTER, alternative)
            agree = False
        elif target in pack:
            agree = False
        elif advanced.get() and any(c.role is Role.SEER and c.target == target and c.is_wolf is False
                                   for c in records(view.events).get(actor, ())):
            agree = False
        elif (not legacy.get() and speech.actor in pack and role in (Role.WOLF, Role.SPY)
              and (role is Role.WOLF or len(view.alive) > 2 * len(pack & view.alive) + 2)
              and infer(view).execution_risks()[target].fox_win < .30
              and any(victim in pack for i, victim in choices.items() if i not in pack)):
            agree = True
        elif actor in choices:
            agree = choices[actor] == target
            other = choices[actor]
            if (not agree and actor in black_reports(view.events).get(other, ())
                    and infer(view).execution_risks()[other].fox_win < 0.30):
                return reply(number, speech, K.COUNTER, other)
        else:
            belief = infer(view)
            risk = belief.execution_risks()[target].fox_win
            if role in (Role.WOLF, Role.MADMAN, Role.SPY):
                agree = risk < 0.30 and belief.probability({target: Role.WOLF}) < 0.25
            elif role is Role.FOX:
                agree = risk > 0.50
            else:
                nudge = _outside_opinions(view, target, speech.actor, choices)
                agree = risk < 0.30 and belief.hostility(target) + nudge >= 0.50
                if (skeptical.get() and agree and advice and not advice.certain
                        and advice.joint is None and not advice.plan):
                    from .motivation import request_concern
                    if request_concern(view.events, view.day, speech.actor, target):
                        # Can I justify this commitment without the requester's
                        # report or the support they may have mobilised?
                        independent = infer(view, omit_testimony=speech.actor)
                        agree = (independent.hostility(target) >= .5
                                 and independent.execution_risks()[target].fox_win < .30)
    return reply(number, speech, K.AGREE if agree else K.DISSENT)


def _commitments(view, kind):
    if coordinated.get():
        return ledger(view.events, view.day).orders(kind, view.alive)
    today = speeches(view.events, view.day)
    active = {}
    for e in today:
        if e.claim and (e.claim.retract or e.claim.role is not POWERS[kind][0]):
            active.pop(e.actor, None)
        if (e.dialogue and e.dialogue.kind is K.AGREE
                and today[e.dialogue.reply_to - 1].dialogue.kind is kind):
            active[e.actor] = e.dialogue.target
    return active


def _appeal(view):
    """A public appeal is a proposal, never a confirmation of another seat's role."""
    actor = view.seat
    role = dict(view.known_roles)[actor]
    others = sorted(view.alive - {actor})
    if len(view.alive) in (3, 5) and role in (Role.WOLF, Role.MADMAN):
        belief = infer(view)
        wolves = len(view.alive) // 2
        if (belief.living_counts(Role.WOLF).get(wolves, 0) >= 0.80
                and belief.living_counts(Role.FOX).get(1, 0) < 0.15):
            ally = Role.WOLF if role is Role.MADMAN else Role.MADMAN
            helper = max(others, key=lambda i: belief.probability({i: ally}))
            if belief.probability({helper: ally}) >= 0.65:
                target = min((i for i in others if i != helper),
                             key=lambda i: belief.probability({i: Role.WOLF}))
                if belief.probability({target: Role.WOLF}) < 0.25:
                    return Dialogue(K.PP, helper, target)
    if view.variant != "B" and role not in (Role.FOX, Role.BAT) and len(view.alive) <= 6:
        belief = infer(view)
        target = max(others, key=lambda i: belief.probability({i: Role.FOX}))
        if belief.probability({target: Role.FOX}) >= 0.60:
            return Dialogue(K.FOX, target=target)
    return None


def _coordinate(view, choices):
    """Seek information in A, distribute protection in F, or suggest a revival in C."""
    kind = {"A": K.DIVINE, "F": K.GUARD, "C": K.REVIVE}.get(view.variant)
    if kind is None or (kind is K.REVIVE and view.day < 3) or active(view):
        return None
    claimed = active_claims(view.events)
    prior = _commitments(view, kind)
    volunteers = [i for i in sorted(view.alive - {view.seat}) if i not in prior
                  and claimed.get(i) is POWERS[kind][0]]
    if not volunteers:
        return None
    to = volunteers[0]
    excluded = set(prior.values()) | {to}
    if kind is K.DIVINE:
        excluded.update(c.target for c in records(view.events)[to])
        excluded.update(choices.values())
    targets = [i for i in range(10) if i not in excluded and _available(view, kind, i)]
    if not targets:
        return None
    belief = infer(view)
    if kind is K.DIVINE:
        def value(i):
            p = belief.probability({i: Role.WOLF})
            return belief.probability({i: Role.FOX}) + p * (1 - p)
        target = max(targets, key=value)
        if not value(target):
            return None
    else:
        target = min(targets, key=belief.hostility)
        if belief.hostility(target) >= 0.35:
            return None
    return Dialogue(kind, to, target)


def _audience(view, candidates, seed):
    """Rotate equally suitable listeners, never using their actual roles."""
    seats = sorted(candidates)
    if not advanced.get() or len(seats) < 2:
        return seats
    today = speeches(view.events, view.day)
    turns = Counter(e.actor for e in today)
    asked = Counter(e.dialogue.to for e in view.events if isinstance(e, Speech)
                    and e.dialogue and e.dialogue.reply_to is None)
    Random(f"ask:{seed}:{view.day}:{view.seat}:{len(today)}").shuffle(seats)
    return sorted(seats, key=lambda i: (asked[i], turns[i]))


def propose_dialogue(view: View, *, initiate: bool = False, seed: int = 0) -> Dialogue | None:
    """Answer first. Optional AI openings are bounded and cannot trigger reply loops."""
    if view.phase is not Phase.DAY or view.seat not in view.alive:
        return None
    waiting = pending(view)
    if not waiting and not initiate:
        return None
    today = speeches(view.events, view.day)
    choices = ({i: e.nomination for i, e in positions(today, view.day).items()}
               if coordinated.get() else {e.actor: e.nomination for e in today if e.nomination is not None})
    if waiting:
        return _respond(view, *waiting[0], choices)
    starts = [e for e in today if e.dialogue and e.dialogue.reply_to is None
              and e.dialogue.kind not in OPINIONS]
    if len(starts) >= 2 or view.minutes < 60 or any(e.actor == view.seat for e in starts):
        return None
    if not any(e.dialogue.kind in (K.FOX, K.PP) for e in starts):
        appeal = _appeal(view)
        if appeal:
            return appeal
    if not any(e.dialogue.kind in POWERS for e in starts):
        request = _coordinate(view, choices)
        if request:
            return request
    excluded = {view.seat, *(e.dialogue.to for e in starts)}
    if not legacy.get() and (probe := _probe(view, choices, excluded, seed)):
        return probe
    if view.seat in choices:
        target = choices[view.seat]
        undecided = _audience(view, view.alive - excluded - {target} - choices.keys(), seed)
        opinions = stances(view.events, view.day)
        if any(subject == target and sign < 0 for (_, subject), sign in opinions.items()):
            # When someone has spoken up for our suspect, ask a third seat before
            # asking for votes. Avoid polling the same table twice on one subject.
            neutral = [i for i in undecided if (i, target) not in opinions]
            if neutral and not any(e.dialogue.kind is K.OPINION and e.dialogue.target == target
                                   for e in starts):
                return Dialogue(K.OPINION, neutral[0], target)
        if undecided:
            return Dialogue(K.VOTE, undecided[0], target)
    speakers = [i for i in choices if i not in excluded]
    if speakers:
        return Dialogue(K.WHY, speakers[-1])
    listeners = _audience(view, view.alive - excluded, seed)
    return Dialogue(K.ASK, listeners[0]) if listeners else None


def _ballot_answer(view, subject):
    """Describe the last completed day without inventing an unrecorded motive."""
    day = view.day - 1
    actor = view.seat
    votes = [(e.round, dict(e.votes)[actor]) for e in view.events
             if isinstance(e, Ballot) and e.day == day and actor in dict(e.votes)]
    if not votes:
        return "昨日は投票していないよ。"
    _, final = votes[-1]
    targets = [t for _, t in votes]
    if subject is not None and subject not in targets:
        return f"昨日は席{subject}には入れていないよ。最後は席{final}に投票した。"
    target = final if subject is None else subject
    sequence = " → ".join(f"席{t}" for t in targets)
    lead = f"昨日の票は{sequence}。" if len(votes) > 1 else f"昨日は席{target}に入れたよ。"
    history = speeches(view.events, day)
    announced = next((e.nomination for e in reversed(history)
                      if e.actor == actor and e.nomination is not None), None)
    if coordinated.get():
        call = positions(history, day).get(actor)
        announced = call.nomination if call else None
    note = next((m for m in reversed(view.vote_memory)
                 if m.day == day and m.target == target), None)
    if note:
        if note.proposal is not None and target != note.proposal:
            lead += f"提案した席{note.proposal}から変えたよ。"
        if len(votes) > 1:
            lead += f"第{note.round}回は、"
        return lead + note.account
    if target == announced:
        return lead + "議論で挙げた候補に投票したんだ。"
    if announced is not None:
        lead += f"提案した席{announced}と違うのは確かだよ。"
    for e in reversed(history):
        if e.claim and e.claim.target == target and e.claim.is_wolf:
            return lead + f"昨日、席{e.actor}が席{target}に●を出していたね。"
    if len(set(targets)) > 1:
        return lead + "同票の後に投票先を変えたよ。"
    return lead + "決め手になる根拠までは示せないな。"


def _probe(view, choices, excluded, seed=0):
    """Different approaches to testing public stories. No secret motive is spoken."""
    actor = view.seat
    others = _audience(view, view.alive - excluded, seed)
    if actor in (4, 8):
        last = [dict(e.votes) for e in view.events if isinstance(e, Ballot) and e.day == view.day-1]
        if last:
            for i in others:
                nominees = [e.nomination for e in speeches(view.events, view.day-1)
                            if e.actor == i and e.nomination is not None]
                if coordinated.get():
                    call = positions(view.events, view.day-1).get(i)
                    nominees = [call.nomination] if call else []
                if i in last[-1] and (last[0][i] != last[-1][i] or
                                      (nominees and nominees[-1] != last[-1][i])):
                    return Dialogue(K.BALLOT, i)
    if actor in (2, 9):
        critic = next((i for i in others if choices.get(i) == actor), None)
        if critic is not None:
            return Dialogue(K.WHY, critic)
    if actor in (1, 6, 7) and actor in choices and not any(
            e.dialogue and e.dialogue.kind is K.OPINION for e in speeches(view.events, view.day)):
        target = choices[actor]
        for i in others:
            if i != target and i not in choices and (i, target) not in stances(view.events, view.day):
                return Dialogue(K.OPINION, i, target)
    return None
