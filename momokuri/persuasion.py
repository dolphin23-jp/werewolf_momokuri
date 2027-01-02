"""Model expressed priorities, not another seat's private state.

Only the public address and premise are attached to a speech. Diagnostics
are computed at decision time and kept out of the live journal.
"""
from dataclasses import asdict, dataclass
from functools import lru_cache

from .version import skeptical
from . import motivation
from .claims import records
from .events import Argument, Ballot, DialogueKind as K
from .positions import ledger
from .roles import Role as R


@dataclass(frozen=True)
class Objection(Argument):
    concern: str = ""
    source: int | None = None


@dataclass(frozen=True)
class Address(Argument):
    listener: int = -1
    concern: str = ""
    number: int = 0


LABEL = dict(motive="誘導の利害", honest="○を吊る代償", source="判定の信用", safety="残りの吊り数", denial="判定役の襲撃",
             ability="能力役の保全", check="明日の照合", fox="狐勝ちの回避",
             evidence="疑いの根拠", interest="提案者の利害", order="処刑の順序")


@dataclass(frozen=True)
class Cue:
    number: int
    concern: str
    subject: int | None
    basis: str


def objections(view, n, e):
    """Available to the human from the very same public facts as the AIs."""
    from .continuation import exposure
    a = e.argument
    if a.kind in ("question", "challenge", "defend", "concede"):
        return []
    t, other = a.target, a.alternative
    def ask(reason, source=None):
        return Objection("challenge", t, other, reply_to=n, concern=reason, source=source)
    stories = records(view.events)
    sources = [i for i, cs in stories.items()
               if any(c.role == R.SEER and c.target == t for c in cs)]
    if a.kind == "preserve":
        sources.append(other)
    if a.kind == "inspect":
        sources.append(a.witness)
    options = [ask("source", i) for i in dict.fromkeys(sources) if i != view.seat and i in stories]
    options.extend(ask("honest", i) for i in stories
                   if any(c.role == R.SEER and c.target == t and c.is_wolf is False for c in stories[i]))
    options.append(ask("safety"))
    readers = exposure(view, a)
    if len(readers) == 1:
        options.append(ask("denial", readers[0]))
    if skeptical.get() and motivation.interest(view.events, view.day, e.actor, a):
        options.append(ask("motive", e.actor))
    elif e.actor == other:
        options.append(ask("interest"))
    return options


def question(view, a):
    if a.concern == "motive":
        old = ledger(view.events, view.day).speeches[a.reply_to-1].argument
        concern = motivation.interest(view.events, view.day, a.source, old)
        fact = "自分が助かる案だよね。" if a.source == a.alternative else concern.fact
        return f"席{a.source}、" + fact + concern.challenge
    t, o = a.target, a.alternative
    return {
        "honest": f"席{a.source}が真で席{t}が○だとしても、席{o}より先に吊る価値がある？",
        "source": f"席{a.source}の申告を信用しきれない。そこを根拠から外しても席{t}を先に吊る？",
        "safety": f"吊り余裕が心配。席{t}を外して今夜も一人減ったら、席{o}を先に吊るより危なくない？",
        "denial": f"席{a.source}が今夜噛まれたら？ 判定がなくても席{o}より席{t}を先に吊る理由はある？",
        "interest": f"自分が残れる案だよね。席{t}を疑う根拠を他にも出してほしい。",
    }[a.concern]


def cues(view, listener, t, other):
    """Latest independent cues, scoped to the two candidates and active claims."""
    from .deliberation import latest
    book = ledger(view.events, view.day)
    stories = records(view.events)
    live = latest(view.events, view.day).get(listener)
    pair = {t, other}
    relevant = pair | {i for i, cs in stories.items() if any(c.target in pair for c in cs)}
    positions = book.positions()

    def stance(n, who, support):
        # Supporting a report and protecting the reporter are distinct:
        # a reported white makes execution costly for this listener.
        if who not in stories:
            return Cue(n, "evidence", who, "支持" if support else "疑い")
        if not support:
            return Cue(n, "source", who, "疑い")
        for c in stories[who]:
            if c.role == R.SEER and c.target == t:
                if c.is_wolf is False:
                    return Cue(n, "check", who, "吊り候補に○の占い師を支持")
                if c.is_wolf is True:
                    return Cue(n, "evidence", who, "吊り候補に●の占い師を支持")
        return Cue(n, "ability", who, "申告への支持")

    signals = {}
    for n, e in enumerate(book.speeches, 1):
        if e.actor != listener:
            continue
        a = e.argument
        if a and {a.target, a.alternative} == pair:
            if isinstance(a, Objection):
                signals["objection"] = Cue(n, a.concern, a.source, "本人の異議")
            elif a.kind == "challenge":
                signals["objection"] = Cue(n, "evidence", a.target, "根拠への異議")
            elif live and live[0] == n:
                lens = {"verify":"check", "inspect":"check", "preserve":"ability",
                        "delay":"fox", "survive":"safety"}.get(a.kind, "evidence")
                signals["case"] = Cue(n, lens, a.alternative, "本人の進行案")
        msg = e.dialogue
        if msg and msg.kind == K.WITHDRAW:
            signals.pop("vote", None)
        if e.nomination in pair and positions.get(listener) is e:
            signals["vote"] = Cue(n, "order", e.nomination, "本人の吊り候補")
        if msg and msg.kind in (K.SUSPECT, K.SUPPORT):
            signals.pop(("trust", msg.target), None)
            if msg.target in relevant:
                if (prior := signals.get("objection")) and prior.subject == msg.target:
                    signals.pop("objection")
                signals["trust", msg.target] = stance(n, msg.target, msg.kind == K.SUPPORT)
        if e.trust in relevant and e.trust in stories:
            if (prior := signals.get("objection")) and prior.subject == e.trust:
                signals.pop("objection")
            signals["trust", e.trust] = stance(n, e.trust, True)
        if e.claim and not e.claim.retract and e.claim.target in pair and e.claim.role == R.SEER:
            signals["report", e.claim.target] = Cue(n, "evidence", e.claim.target, "本人の占い報告")
    result = []
    for key, c in signals.items():
        if isinstance(key, tuple) and key[0] == "report":
            report = book.speeches[c.number-1].claim
            if report not in stories.get(listener, ()):
                continue
            # A conflict suggests a reason for rejecting a premise even
            # without an explicit objection. It does not prove sincerity.
            for i, cs in stories.items():
                if i != listener and any(x.role == R.SEER and x.target == c.subject
                                         and x.is_wolf != report.is_wolf for x in cs):
                    result.append(Cue(c.number, "source", i, "本人と割れた占い判定"))
        elif c.subject is not None and (c.concern in ("source", "honest", "ability", "denial")
                                        or isinstance(key, tuple) and key[0] == "trust"):
            if any(x.actor == c.subject and x.claim and
                   (x.claim.retract or c.subject not in stories or x.claim.role != stories[c.subject][-1].role)
                   for x in book.speeches[c.number:]):
                continue
        result.append(c)
    return sorted(result, key=lambda c: -c.number)


def fit(a, cue, observer, stories):
    """Reject circular appeals. Prefer an argument meeting the stated objection."""
    kind, subject = cue.concern, cue.subject
    t, o = a.target, a.alternative
    if kind == "source":
        depends = (a.kind == "preserve" and o == subject or a.kind == "inspect" and a.witness == subject
                   or a.kind in ("verify", "pressure") and any(c.target == t for c in stories.get(subject, ())))
        if depends:
            return 0.
    if kind == "ability" and subject == t and a.kind == "pressure":
        return 0.
    if kind == "order" and subject == t:
        return 0.
    if any(c.target == t and c.is_wolf is not None and c.role == R.SEER
           for c in stories.get(observer.seat, ())):
        return 0.
    if a.kind == "preserve":
        trust = observer.trust[o]
        if trust is not None and trust < .1 and subject != o:
            return 0.
    matches = {"motive": ("verify", "survive", "delay"), "honest": ("survive", "delay"), "safety": ("survive", "delay"), "denial": ("survive", "preserve", "pressure"),
               "ability": ("preserve", "inspect"), "check": ("verify", "inspect"),
               "fox": ("delay",), "evidence": ("pressure", "verify"), "interest": ("verify", "survive"),
               "order": ("survive", "verify", "inspect", "preserve"), "source": ("survive", "delay", "inspect", "preserve")}
    if kind == "ability" and a.kind == "preserve" and subject != o:
        return .5
    return 1. if a.kind in matches[kind] else .5


def select(view, feasible):
    """Choose a listener and a defensible public reason for an already chosen order."""
    from .perspective import perspective
    from .debate import public
    options = [(quality, a) for quality, a in feasible if quality > 0]
    if not options:
        return None
    stories = records(view.events)
    board = perspective(public(view))
    best = None
    for quality, a in options:
        t, o = a.target, a.alternative
        for listener in sorted(view.alive - {view.seat, t}):
            row = board.observer(listener)
            signals = cues(view, listener, t, o)
            scenario = motivation.read(view.events, view.day, listener) if skeptical.get() else None
            if scenario and scenario.uncertain:
                # Do not build an appeal on an outward commitment that
                # might be bait. Look for independent common ground.
                signals = [c for c in signals if c.number not in (scenario.number, scenario.conflict)]
            if not signals:
                continue
            # Address likely opposition or undecided voters, not a locked-in ally.
            reach = (1-row.votes[t]) * (1+row.votes[o])
            if row.votes[t] > .6:
                continue
            relevance = [(fit(a, c, row, stories), c) for c in signals]
            if any(not value for value, c in relevance if c.concern == "source"):
                continue
            match, cue = max(relevance, key=lambda item: (item[0], item[1].number))
            if not match:
                continue
            # Relative ranking only; no claim of calibrated conversion probabilities.
            # Re-score for a sceptic under the public alternative in
            # which their contested speaker's testimony carries no weight.
            from .judgment import speech_merit
            effective = quality
            for c in signals:
                if c.concern == "source" and c.subject in stories:
                    alt = without_report(public(view), c.subject)
                    effective = min(effective, speech_merit(view, a, alt, alt))
            if effective <= 0:
                continue
            if scenario and scenario.uncertain and a.kind == "pressure":
                continue
            rank = effective * reach * match
            if best is None or rank > best[0]:
                best = rank, Address(**asdict(a), listener=listener, concern=cue.concern, number=cue.number)
    return best[1] if best else None


def address_text(view, a, body):
    e = ledger(view.events, view.day).speeches[a.number-1]
    if a.concern == "order" and e.nomination is not None:
        opening = (f"席{e.nomination}を挙げていたね。" if skeptical.get()
                   else f"席{e.nomination}を挙げていたけど、")
    elif a.concern == "source" and e.claim:
        opening = "判定が割れているから、別の面から考えたい。"
    elif e.trust is not None or (e.dialogue and e.dialogue.kind == K.SUPPORT):
        who = e.trust if e.trust is not None else e.dialogue.target
        if a.concern == "check":
            opening = f"席{who}を信じてるなら、その○の席{a.target}は吊りたくないよね。"
        else:
            opening = f"席{who}を信用しているんだね。"
    elif e.dialogue and e.dialogue.kind == K.SUSPECT:
        who = e.dialogue.target
        opening = f"席{who}が気になるんだね。"
        if a.concern == "source":
            opening += "その申告に頼らず考えてみよう。"
    else:
        opening = {"ability":"残す役の話なら、", "source":"その申告を前提にせず考えよう。",
                   "safety":"吊りを無駄にしないために、", "check":"明日の確認方法だけど、",
                   "denial":"判定が出ない場合も考えたい。", "fox":"狐勝ちを避けるなら、",
                   "interest":"私の利害とは別に考えて。", "evidence":"判定と根拠を比べよう。"
                   }.get(a.concern, "順番を考え直したい。")
    if a.alternative == view.seat and a.kind in ("preserve", "verify"):
        opening += "私の吊り逃れに見えるかもしれないけど、"
    if a.kind == "preserve" and view.seat == a.alternative:
        body = body.replace(f"席{view.seat}が真の", "私が真の")
    if a.kind == "verify":
        from .continuation import exposure
        if len(exposure(view, a)) > 1:
            body += "ただ、霊能も割れたら真偽は決められない。"
    lead = "で" if a.concern == "order" else "の件。"
    return f"席{a.listener}、#{a.number}{lead}" + opening + body


def personal_objection(view, n, e):
    """Question a disputed source or test a publicly supported white."""
    signals = cues(view, view.seat, e.argument.target, e.argument.alternative)
    for q in objections(view, n, e):
        if q.concern == "honest" and (q.source == view.seat or any(
                c.concern == "check" and c.subject == q.source for c in signals)):
            return q
        if q.concern == "source" and any(c.concern == "source" and c.subject == q.source for c in signals):
            return q
    if skeptical.get():
        return next((q for q in objections(view, n, e) if q.concern == "motive"), None)
    return None


def addressed_objection(view, ref):
    book = ledger(view.events, view.day)
    for n, e in reversed(list(enumerate(book.speeches, 1))):
        a = e.argument
        if a and a.kind == "challenge" and a.reply_to == ref:
            if isinstance(a, Objection):
                return n, e.actor, a
            old = book.speeches[ref-1].argument
            from .continuation import exposure
            from .debate import public_margin, public
            lens, source = "evidence", None
            if old.kind in ("verify","inspect"):
                readers = exposure(view, old)
                if old.kind == "inspect" and old.alternative not in (old.probe, old.witness):
                    lens = "order"
                elif public_margin(public(view))[0] >= .5:
                    lens = "safety"
                elif len(readers) == 1:
                    lens, source = "denial", readers[0]
            elif old.kind == "preserve":
                lens = "ability"
            elif book.speeches[ref-1].actor == old.alternative:
                lens = "interest"
            return n, e.actor, Objection(**asdict(a), concern=lens, source=source)
    return None


@lru_cache(maxsize=16)
def without_report(public_view, source):
    """Omit the speaker's direct testimony factors, preserving public chronology."""
    from .inference import infer
    from .debate import routes
    return routes(public_view, infer(public_view, omit_testimony=source))


def conditional_board(view, objection, belief):
    """Recompute from this seat's own information. A private contradiction
    never becomes a public accusation or a new fact for other listeners.
    """
    from .inference import infer
    from .debate import routes
    if objection.concern in ("source", "motive"):
        branch = infer(view, omit_testimony=objection.source)
    else:
        branch = belief.assuming_story(objection.source)
    return routes(view, branch) if branch is not None else None


def independent_margin(board, a):
    """Compare without premiums for promised future information."""
    def net(i):
        r = board[i]
        return r.removal - r.loss - r.fox_risk + r.margin
    return net(a.target) - net(a.alternative)


def argument_case(view, ref, old, objection):
    """Find a public reason that survives the actual challenge, or say what failed."""
    from .debate import public, _board
    from .deliberation import backup, citation
    from .revision import invalid
    t, o = old.target, old.alternative
    issue, who = objection.concern, objection.source
    if reason := invalid(view, ref):
        return None, reason+"。"
    if issue == "honest":
        from .inference import infer
        shared = public(view)
        board = conditional_board(shared, objection, infer(shared))
        if board is None:
            return None, f"席{who}の申告全体が公開情報と両立しない。前提を整理し直そう。"
        prefix = f"席{who}が真なら席{t}は狼じゃない。"
        if board[o].danger > board[t].danger+.01 and independent_margin(board, old) >= 0:
            return prefix+f"それでも今夜一人減るなら席{o}吊りの方が村負けの危険が高い。", None
        return None, prefix+f"その場合に席{t}を犠牲にしてまで席{o}を残す根拠が足りない。"
    if issue == "motive":
        # Ask whether this order survives even if the beneficiary is
        # advocating it for selfish reasons. No self-corroboration.
        board = without_report(public(view), who)
        margin = independent_margin(board, old)
        citation_text = citation(view, t, exclude=(who,))
        if margin >= 0 and board[t].danger + .01 < board[o].danger:
            return f"私の申告を外しても、席{o}を先に吊る方が明日までに村が負けやすい。", None
        if margin >= 0 and citation_text:
            return "私以外の根拠を挙げるよ。" + citation_text, None
        return None, f"私の立場を抜きにすると席{t}を先にする理由が足りない。"
    if issue == "source":
        board = without_report(public(view), who)
        line = f"席{who}の申告をいったん割り引くと、"
        if board[t].danger+.05 < board[o].danger:
            return line + f"夜に一人減った場合に席{o}吊りの方が村負けに近い。", None
        independent = citation(view, t, exclude=(who,))
        margin = independent_margin(board, old)
        if independent and margin >= 0:
            return f"席{who}以外の根拠もある。" + independent, None
        if (o != who and o in records(view.events) and board[o].loss > board[t].loss+.08
                and margin > 0 and o != view.seat):
            return line+f"それでも席{o}の能力を失う危険の方が大きい。", None
        return None, line+f"席{t}を先にする理由が弱い。席{who}をどう見分けるかから考えたい。"
    board = _board(public(view))
    if issue == "safety":
        from .debate import public_margin
        _, slots = public_margin(public(view))
        count = f"{slots[0]}〜{slots[-1]}" if len(slots)>1 else str(slots[0])
        prefix = f"夜に人間が一人ずつ減るなら残りは目安{count}吊り。"
        if board[t].danger > board[o].danger+.01:
            return None, prefix+f"確かに席{t}吊りの方が次の投票までに負けやすい。"
        if board[o].danger > board[t].danger+.01:
            return prefix+f"席{o}を先に吊る方が明日までに村が負けやすい。", None
        reason = citation(view, t)
        if reason and board[t].wolf > board[o].wolf and board[t].value >= board[o].value:
            return prefix+reason, None
        return None, prefix+f"余裕がない場合に席{t}を先に吊るだけの根拠は示せない。"
    if issue == "interest":
        reason = citation(view, t)
        return (("自分が助かるのは確かだよ。ただ、"+reason, None) if reason else
                (None, "自分が残れる以外に、相手を先に吊る具体的な根拠が弱い。"))
    reason = backup(view, ref, old)
    if issue == "denial":
        prefix = f"席{who}が噛まれても、"
        return (prefix+reason, None) if reason else (None, f"席{who}が噛まれたら判定を使えない。別の根拠が足りない。")
    if issue == "order":
        return ("占い先だけなら同じだね。ただ、"+reason, None) if reason else (None, "どちらを吊っても同じ占いはできるね。")
    return reason, f"席{o}より席{t}を先に吊る理由が弱かった。"


def response(view, a):
    n, who, q = addressed_objection(view, a.reply_to)
    old = ledger(view.events, view.day).speeches[a.reply_to-1].argument
    yes, no = argument_case(view, a.reply_to, old, q)
    lead = f"席{who}、#{n}への返事だよ。"
    if a.kind == "defend":
        return lead + yes + f" #{a.reply_to}の順番を維持する。"
    return lead + (no or "挙げた利点だけでは押し切れないと思う。") + f" #{a.reply_to}の案を取り下げる。"


def describe(view, a):
    """Freeze a compact prediction before speaking. No hidden information in speech."""
    from .perspective import perspective
    from .debate import public
    if isinstance(a, Address):
        listener, lens, ref = a.listener, a.concern, a.number
    elif a.kind in ("defend", "concede"):
        ref, listener, q = addressed_objection(view, a.reply_to)
        lens = q.concern
    else:
        return None
    row = perspective(public(view)).observer(listener)
    observed = cues(view, listener, a.target, a.alternative)
    role = dict(view.known_roles)[view.seat]
    aim = ("村の能力を削る方向へ誘導" if role in (R.WOLF,R.SPY,R.MADMAN)
           else "狐勝ちの機会を残す" if role == R.FOX else "処刑順の比較")
    if a.alternative == view.seat:
        aim += "（自分も処刑を免れる）"
    if a.kind == "concede":
        aim = "異議を受けて提案を撤回"
    return dict(day=view.day, actor=view.seat, number=len(ledger(view.events, view.day).speeches)+1,
                listener=listener, ref=ref, focus=LABEL[lens], aim=aim, target=a.target,
                other=a.alternative, vote=row.votes[a.target], alternative=row.votes[a.alternative],
                cues=[dict(number=c.number, basis=c.basis, focus=LABEL[c.concern], subject=c.subject) for c in observed],
                kind=a.kind)


def review(events, predictions):
    first = {b.day:dict(b.votes) for b in events if isinstance(b, Ballot) and b.round==1}
    return [dict(p, actual=first.get(p["day"], {}).get(p["listener"])) for p in predictions]
