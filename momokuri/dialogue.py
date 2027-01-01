"""Optional interactive discussion. Only public speech enters the shared log."""

import re
from unicodedata import normalize

from .claims import active_claims, black_reports, records
from .events import Ability, Dawn, Dialogue, DialogueKind, Phase, Speech, View
from .game import Game
from .inference import infer
from .rebuttal import speeches
from .roles import Role
from .talk import propose_plan

K = DialogueKind
_QUESTIONS = {K.ASK, K.WHY}
_POWERS = {
    K.DIVINE: (Role.SEER, "占って"),
    K.GUARD: (Role.HUNTER, "護衛して"),
    K.REVIVE: (Role.MAGICIAN, "蘇生して"),
}
_REQUESTS = {K.VOTE, K.PP, *_POWERS}
_REPLIES = {K.AGREE, K.DISSENT, K.ANSWER, K.REFUSE}
_SEAT = r"(?:席|@)?([0-9])(?:番|さん)?"
_ADDRESS = _SEAT + r"(?:[、,:]|(?![0-9]))"
_RESPONSES = {"賛成": K.AGREE, "同意": K.AGREE, "反対": K.DISSENT,
              "回答拒否": K.REFUSE, "答えない": K.REFUSE}


def pending(view: View) -> tuple[tuple[int, Speech], ...]:
    """Direct requests awaiting this seat's answer today, newest first."""
    if view.phase is not Phase.DAY or view.seat not in view.alive:
        return ()
    today = speeches(view.events, view.day)
    done = {e.dialogue.reply_to for e in today if e.dialogue and e.actor == view.seat}
    return tuple((i, e) for i, e in reversed(list(enumerate(today, 1)))
                 if i not in done and e.dialogue and e.dialogue.to == view.seat
                 and e.dialogue.kind in _QUESTIONS | _REQUESTS)


def _reply(number, speech, kind, target=None):
    if kind in (K.AGREE, K.DISSENT):
        target = speech.dialogue.target
    return Dialogue(kind, speech.actor, target, number)


def _latest(view, kind, target=None, number=None):
    for n, speech in pending(view):
        if number is not None and n != number:
            continue
        if kind is K.REFUSE or (kind is K.ANSWER) == (speech.dialogue.kind in _QUESTIONS):
            return _reply(n, speech, kind, target)
    raise ValueError("対応する未回答の質問や依頼がありません。")


def parse_dialogue(view: View, text: str) -> Dialogue | None:
    """Match the entire utterance. Ordinary chat cannot accidentally issue orders."""
    if not isinstance(text, str):
        raise ValueError("発言を入力してください。")
    value = normalize("NFKC", text).strip()
    line = re.sub(r"\s+", "", value).rstrip("。?!")
    match = re.fullmatch(r"(?:#([0-9]{1,3}))?(.*)", line)
    number = int(match[1]) if match[1] else None
    body = match[2]
    if body in _RESPONSES:
        return _latest(view, _RESPONSES[body], number=number)
    if re.fullmatch(r"(?:#[0-9]{1,3}\s*)?回答[\s:、]+\S.*", value, re.S):
        return _latest(view, K.ANSWER, number=number)
    if m := re.fullmatch(_SEAT + r"(?:を疑う|が怪しい)", body):
        if number is not None or any(e.dialogue.kind in _QUESTIONS for _, e in pending(view)):
            return _latest(view, K.ANSWER, int(m[1]), number)
        return Dialogue(K.NOMINATE, target=int(m[1]))
    if number is not None:
        return None
    if m := re.fullmatch(_ADDRESS + r"(?:誰を疑う|誰を疑ってる|誰が怪しい|誰に投票する|誰を吊りたい)", line):
        return Dialogue(K.ASK, int(m[1]))
    if m := re.fullmatch(_ADDRESS + r"(?:なぜ|どうして|理由は|理由を教えて|その理由を聞かせて)", line):
        return Dialogue(K.WHY, int(m[1]))
    if m := re.fullmatch(_ADDRESS + _SEAT + r"(?:に投票して|に入れて|を吊って)", line):
        return Dialogue(K.VOTE, int(m[1]), int(m[2]))
    for kind, (_, verb) in _POWERS.items():
        if m := re.fullmatch(_ADDRESS + _SEAT + "を" + verb, line):
            return Dialogue(kind, int(m[1]), int(m[2]))
    if m := re.fullmatch(_SEAT + r"(?:を吊ろう|を吊りたい|に投票する|に入れる)", line):
        return Dialogue(K.NOMINATE, target=int(m[1]))
    if m := re.fullmatch(_SEAT + r"(?:は狐|が狐|は妖狐|は狐だと思う)", line):
        return Dialogue(K.FOX, target=int(m[1]))
    if m := re.fullmatch("(?:" + _ADDRESS + r")?(?i:pp)[:、]?" + _SEAT, line):
        return Dialogue(K.PP, int(m[1]) if m[1] else None, int(m[2]))
    return None


def _available(view, kind, target):
    if kind is K.REVIVE:
        return view.variant == "C" and view.day >= 3 and target not in view.alive
    return target in view.alive and not (kind is K.GUARD and view.variant == "B")


def _reason(view, actor, target):
    # Never quote a private reading, attack, vote, probability or planner motive.
    if target == 0 and view.variant != "B" and any(
            isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing for e in view.events):
        return "初夜は護衛できないのに、襲撃先の席0が生きてたよね。狐を疑ってる。"
    witnesses = black_reports(view.events).get(target, set())
    if actor in witnesses:
        return f"占いで席{target}に●を出したからだよ。"
    if witnesses:
        return f"席{min(witnesses)}の席{target}への●が気になる。"
    if any(e.actor == target and e.nomination == actor for e in speeches(view.events, view.day)):
        return f"席{target}が私を吊り候補にした理由に納得できないんだ。"
    return f"まだ決め手はないよ。席{target}の考えをもう少し聞きたいな。"


def _render(view, msg):
    """Validate even hand-built dialogue against public facts before changing state."""
    kind, to, target, number = msg.kind, msg.to, msg.target, msg.reply_to
    actor = view.seat
    if not isinstance(kind, K) or any(type(i) is not int or i not in range(10)
                                     for i in (to, target) if i is not None):
        raise ValueError("席番号は0から9で指定してください。")
    if to is not None and (to == actor or to not in view.alive):
        raise ValueError("相手はほかの生存者を選んでください。")
    if kind in _REPLIES:
        source = dict(pending(view)).get(number) if type(number) is int else None
        if source is None or msg != _latest(view, kind, target, number):
            raise ValueError("この発言には返信できません。")
        request = source.dialogue.kind
        lead = f"席{to}、"
        if kind is K.ANSWER:
            if target is None:
                return lead + "まだ一人に絞れないな。占いの報告とみんなの意見を聞いて決めたい。", None
            if target not in view.alive or target == actor:
                raise ValueError("疑う相手はほかの生存者を選んでください。")
            return lead + f"今は席{target}を疑ってる。" + _reason(view, actor, target), target
        if kind is K.REFUSE:
            if target is not None:
                raise ValueError("回答拒否では対象を指定できません。")
            return lead + "今は答えを伏せておくよ。", None
        if kind is K.DISSENT:
            return lead + f"席{target}への提案には反対だよ。", None
        if request in _POWERS:
            verb = {K.DIVINE: "占う", K.GUARD: "護衛する", K.REVIVE: "蘇生してみる"}[request]
            return lead + f"賛成。今夜は席{target}を{verb}よ。", None
        return lead + f"賛成。私も席{target}に入れたい。", target

    if number is not None or (to is None and kind not in (K.NOMINATE, K.FOX, K.PP)):
        raise ValueError("発言の宛先が正しくありません。")
    if kind in _QUESTIONS:
        if target is not None:
            raise ValueError("質問の対象は一人だけです。")
        return f"席{to}、" + ("誰を疑ってる？" if kind is K.ASK else "その理由を聞かせて？"), None
    if target is None or not _available(view, kind, target) or target == to:
        raise ValueError("この提案ではその対象を選べません。")
    if kind in _POWERS:
        return f"席{to}、今夜は席{target}を{_POWERS[kind][1]}くれない？", None
    if actor == target or (kind in (K.NOMINATE, K.FOX) and to is not None):
        raise ValueError("ほかの生存者を吊り候補に選んでください。")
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
    game._say(actor, raw or text, nomination=nomination, dialogue=message)


def requested_target(view: View, ability: Ability) -> int | None:
    """Last publicly accepted request for this night, if still legal and applicable."""
    if view.phase is not Phase.NIGHT or view.seat not in view.alive:
        return None
    kind = {Ability.DIVINE: K.DIVINE, Ability.GUARD: K.GUARD, Ability.REVIVE: K.REVIVE}.get(ability)
    if kind is None or dict(view.known_roles).get(view.seat) is not _POWERS[kind][0]:
        return None
    today = speeches(view.events, view.day)
    for i in range(len(today) - 1, -1, -1):
        e = today[i]
        if e.actor != view.seat:
            continue
        if e.claim and (e.claim.retract or e.claim.role is not _POWERS[kind][0]):
            break
        msg = e.dialogue
        if msg and msg.kind is K.AGREE and today[msg.reply_to - 1].dialogue.kind is kind:
            return msg.target if _available(view, kind, msg.target) else None
    return None


def _respond(view, number, speech, choices):
    """Choose a reply from the listener's own view, never their unsealed vote."""
    msg = speech.dialogue
    actor, target = view.seat, msg.target
    if msg.kind in _QUESTIONS:
        candidate = choices.get(actor)
        if candidate is None and msg.kind is K.ASK:
            plan = propose_plan(view)
            if plan is not None:
                candidate = plan.target
        if candidate is None and msg.kind is K.WHY:
            return _reply(number, speech, K.REFUSE)
        return _reply(number, speech, K.ANSWER, candidate)

    if msg.kind in _POWERS:
        if active_claims(view.events).get(actor) is not _POWERS[msg.kind][0]:
            # Every undeclared seat, including the actual power, can keep quiet.
            return _reply(number, speech, K.REFUSE)
        history = records(view.events).get(actor, ())
        prior = _commitments(view, msg.kind)
        if actor in prior:
            agree = prior[actor] == target
        elif msg.kind is K.DIVINE:
            agree = target not in prior.values() and all(c.target != target for c in history)
        else:
            agree = infer(view).hostility(target) < 0.35
    else:
        role = dict(view.known_roles)[actor]
        pack = {i for i, card in view.known_roles if card is Role.WOLF}
        if msg.kind is K.PP:
            agree = (role in (Role.WOLF, Role.MADMAN) and target not in pack
                     and len(view.alive) <= 5 and (speech.actor in pack or
                     infer(view).probability({speech.actor: Role.WOLF if role is Role.MADMAN
                                              else Role.MADMAN}) >= 0.35))
        elif target in pack:
            agree = False
        elif actor in choices:
            agree = choices[actor] == target
        else:
            belief = infer(view)
            risk = belief.execution_risks()[target].fox_win
            if role in (Role.WOLF, Role.MADMAN, Role.SPY):
                agree = risk < 0.30 and belief.probability({target: Role.WOLF}) < 0.25
            elif role is Role.FOX:
                agree = risk > 0.50
            else:
                agree = risk < 0.30 and belief.hostility(target) >= 0.50
    return _reply(number, speech, K.AGREE if agree else K.DISSENT)


def _commitments(view, kind):
    today = speeches(view.events, view.day)
    return {e.actor: e.dialogue.target for e in today if e.dialogue and e.dialogue.kind is K.AGREE
            and today[e.dialogue.reply_to - 1].dialogue.kind is kind}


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
    if kind is None or (kind is K.REVIVE and view.day < 3):
        return None
    claimed = active_claims(view.events)
    prior = _commitments(view, kind)
    volunteers = [i for i in sorted(view.alive - {view.seat}) if i not in prior
                  and claimed.get(i) is _POWERS[kind][0]]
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


def propose_dialogue(view: View, *, initiate: bool = False) -> Dialogue | None:
    """Answer first. Optional AI openings are bounded and cannot trigger reply loops."""
    if view.phase is not Phase.DAY or view.seat not in view.alive:
        return None
    waiting = pending(view)
    if not waiting and not initiate:
        return None
    today = speeches(view.events, view.day)
    choices = {e.actor: e.nomination for e in today if e.nomination is not None}
    if waiting:
        return _respond(view, *waiting[0], choices)
    starts = [e for e in today if e.dialogue and e.dialogue.reply_to is None]
    if len(starts) >= 2 or view.minutes < 60 or any(e.actor == view.seat for e in starts):
        return None
    if not any(e.dialogue.kind in (K.FOX, K.PP) for e in starts):
        appeal = _appeal(view)
        if appeal:
            return appeal
    if not any(e.dialogue.kind in _POWERS for e in starts):
        request = _coordinate(view, choices)
        if request:
            return request
    excluded = {view.seat, *(e.dialogue.to for e in starts)}
    if view.seat in choices:
        target = choices[view.seat]
        undecided = sorted(view.alive - excluded - {target} - choices.keys())
        if undecided:
            return Dialogue(K.VOTE, undecided[0], target)
    speakers = [i for i in choices if i not in excluded]
    if speakers:
        return Dialogue(K.WHY, speakers[-1])
    listeners = sorted(view.alive - excluded)
    return Dialogue(K.ASK, listeners[0]) if listeners else None
