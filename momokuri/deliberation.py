"""Public replies and follow-up. Keep a proposed test separate from its outcome."""
from . import revision
from .claims import records
from .events import Argument, Ballot, ReasonKind, Speech
from .positions import ledger
from .roles import Role as R
from .votes import intervention, pivotal, vote_reasons


def latest(events, day):
    """One live case per speaker. A defence adds no second vote."""
    live = {}
    for n, e in enumerate(ledger(events, day).speeches, 1):
        a = e.argument
        if not a or a.kind in ("challenge", "question", "defend"):
            continue
        if a.kind == "concede":
            live.pop(e.actor, None)
        else:
            live[e.actor] = (n, e)
    return live


def citation(view, target, *, exclude=()):
    """Cite public, still active evidence. Never use another player's hidden state."""
    for reason in reversed(vote_reasons(view.events)):
        if reason.actor != target:
            continue
        if reason.kind == ReasonKind.WHITE_VOTE:
            return f"{reason.day}日目に席{target}は自分の○の席{reason.target}に投票した。狂人狙いだったのか聞きたい。"
        if intervention(reason, view.events):
            continue
        if reason.kind in (ReasonKind.MISMATCH, ReasonKind.BLACK_DODGE) and pivotal(reason, view.events):
            return (f"{reason.day}日目、席{target}は席{reason.other}を推したのに初票は席{reason.target}。"
                    f"言った通りなら席{reason.other}が吊れていたよ。")
    active = records(view.events)
    reports = [(i, c) for i, cs in active.items() for c in cs
               if c.role == R.SEER and c.target == target and i not in exclude]
    reports.sort(key=lambda item: item[0] != view.seat)
    for i, c in reports:
        if not c.is_wolf:
            continue
        other = next((j for j, r in reports if not r.is_wolf), None)
        if i == view.seat:
            return f"私は{c.night}日目夜の占いで席{target}に●を出したよ。"
        line = f"席{i}の{c.night}日目夜の判定は席{target}●。"
        return line + (f"ただ席{other}の○と割れている。" if other is not None
                       else f"席{i}が真ならここが狼だ。")
    return None


def explain(view, actor):
    """WHY asks about a proposal even if there is no voting pledge."""
    case = latest(view.events, view.day).get(actor)
    if not case:
        return None
    n, e = case
    a = e.argument
    if reason := revision.invalid(view, n):
        return f"#{n}は{reason}。そのままでは使えない。"
    t, o = a.target, a.alternative
    if a.kind == "verify":
        return f"#{n}は席{t}の判定と霊能の照合が目的。霊能が残らなければ真偽は決められないよ。"
    if a.kind == "inspect":
        return f"#{n}は席{a.witness}に席{a.probe}を占ってもらうため。結果が出なければ再検討する。"
    if a.kind == "preserve":
        return f"#{n}は席{o}の能力を残したいから。席{t}が狼と決めたわけじゃない。"
    if a.kind == "delay":
        return f"#{n}は席{o}を先に吊って狐が勝つのを避けたいから。"
    return f"#{n}で席{t}を挙げた。"+(citation(view, t) or f"席{o}と比較したけど、決め手はまだない。")


def challenged(view):
    turns = [(n, e) for n, e in enumerate(ledger(view.events, view.day).speeches, 1) if e.argument]
    if not turns or turns[-1][1].argument.kind != "challenge":
        return None
    ref = turns[-1][1].argument.reply_to
    return next(((n, e) for n, e in latest(view.events, view.day).values() if n == ref), None)


def backup(view, n, a):
    """Can a public case stand after losing the proposed source of information?"""
    if revision.invalid(view, n):
        return None
    from .debate import _board, public
    t, o = a.target, a.alternative
    board = _board(public(view))
    left, right = board[t], board[o]
    from .continuation import exposure
    readers = exposure(view, a)
    lost = readers[0] if len(readers) == 1 else None
    if right.danger - left.danger > .05:
        return f"席{o}を先に吊る方が、夜に人間が一人減ったとき村が負けやすい。"
    if left.danger > right.danger + .05:
        return None
    text = citation(view, t, exclude=(a.witness,) if a.kind == "inspect" else ())
    # In the denial branch, preserving the threatened reader cannot
    # itself be the reason to prefer this order.
    cost = 0. if o == lost else right.loss
    if text and left.removal-left.loss >= right.removal-cost:
        return text
    other_claim = records(view.events).get(o)
    if (o != view.seat and cost > left.loss+.08 and other_claim
            and other_claim[-1].role in (R.SEER, R.MEDIUM, R.HUNTER, R.MAGICIAN)):
        return f"席{o}の申告が本当なら能力を失う。席{t}よりそちらを残したい。"
    return None


def fallback_margin(view, a, board):
    from .continuation import exposure
    readers = exposure(view, a)
    lost = readers[0] if len(readers) == 1 else None

    def net(i):
        r = board[i]
        return r.removal - (0. if i == lost else r.loss) - r.fox_risk + r.margin
    return net(a.target) - net(a.alternative)


def answer(view, n, e):
    from .debate import routes
    from .inference import infer
    from .ballot import VILLAGE
    a = e.argument
    from .version import persuading
    from .persuasion import addressed_objection, argument_case, independent_margin, conditional_board
    issue = addressed_objection(view, n) if persuading.get() else None
    keep = bool(argument_case(view, n, a, issue[2])[0] if issue else backup(view, n, a))
    if keep and dict(view.known_roles)[view.seat] in VILLAGE:
        b = infer(view)
        if issue and issue[2].concern in ("source", "honest", "motive"):
            board = conditional_board(view, issue[2], b)
            keep = board is not None and independent_margin(board, a) >= 0
        else:
            keep = fallback_margin(view, a, routes(view, b)) >= 0
        keep = keep and not revision.invalid(view, n, b)
    return Argument("defend" if keep else "concede", a.target, a.alternative, reply_to=n)


def response_text(view, a):
    n = a.reply_to
    old = ledger(view.events, view.day).speeches[n-1].argument
    if a.kind == "defend":
        lead = "明日の判定がなくても" if old.kind in ("verify", "inspect") else ""
        return f"{lead}#{n}の順番は維持する。" + backup(view, n, old)
    if reason := revision.invalid(view, n):
        return f"#{n}は取り下げる。{reason}。"
    if old.kind in ("verify", "inspect"):
        return (f"#{n}は判定が聞ける前提だった。結果が出ない場合まで考えると、"
                f"席{a.target}を先に吊る根拠が足りない。案を取り下げる。")
    return f"#{n}は取り下げる。席{a.alternative}より席{a.target}を先に吊る理由が弱かった。"


def pairing(belief, speaker, a):
    def both(i):
        return None if i == speaker else belief.probability({speaker: R.WOLF, i: R.WOLF})
    return dict(rescue=both(a.alternative), bus=both(a.target))


def positions_at_vote(view, belief):
    return [dict(number=n, speaker=i, target=e.argument.target, other=e.argument.alternative,
                 before=pairing(belief, i, e.argument))
            for i, (n, e) in latest(view.events, view.day).items()
            if i != view.seat and not revision.invalid(view, n)]


def reconsidered(view, belief):
    """Re-evaluate old hypotheses with the current posterior, without adding evidence."""
    for b in view.events:
        if not isinstance(b, Ballot) or b.round != 1 or b.day >= view.day:
            continue
        votes = dict(b.votes)
        for speaker, (number, e) in latest(view.events, b.day).items():
            if speaker == view.seat:
                continue
            a = e.argument
            yield dict(day=b.day, number=number, speaker=speaker, target=a.target, other=a.alternative,
                       vote=votes.get(speaker), after=pairing(belief, speaker, a))


def repeated_cover(view, speaker, a):
    """A repeated beneficiary warrants scrutiny only if the first ballot followed through."""
    for b in reversed(view.events):
        if not isinstance(b, Ballot) or b.round != 1 or b.day >= view.day:
            continue
        case = latest(view.events, b.day).get(speaker)
        if case:
            n, e = case
            old = e.argument
            if old.alternative == a.alternative and dict(b.votes).get(speaker) == old.target:
                return f"{b.day}日目#{n}でも席{a.alternative}を残す案を出し、席{old.target}に初票"
    return None


def tests(view, day):
    """Bind a test to the witnesses present when it was proposed, before the ballot."""
    from dataclasses import replace
    ballots = [(i, b) for i, b in enumerate(view.events) if isinstance(b, Ballot) and b.day == day]
    if not ballots or ballots[-1][1].executed is None:
        return
    end, first = ballots[0]
    dead = ballots[-1][1].executed
    prefix = replace(view, events=view.events[:end], day=day, alive=frozenset(dict(first.votes)))
    for actor, (n, e) in latest(prefix.events, day).items():
        a = e.argument
        if a.target != dead or a.kind not in ("verify", "inspect") or revision.invalid(prefix, n):
            continue
        basis = revision.trace(prefix, n)
        def current(b):
            return b.active and not any(isinstance(x, Speech) and x.actor == b.actor and x.claim
                                        and (x.claim.retract or x.claim.role != b.role)
                                        for x in view.events[end:])
        sources = [b for b in basis if current(b)]
        if a.kind == "verify":
            readers = sorted({b.actor for b in sources if b.role == R.MEDIUM})
            signs = [(b.actor, b.black) for b in sources if b.role == R.SEER]
            if not signs:
                continue
            probe = dead
        else:
            readers = [a.witness] if any(b.actor == a.witness for b in sources) else []
            signs = []
            probe = a.probe
        yield dict(day=day, number=n, speaker=actor, kind=a.kind, executed=dead,
                   readers=readers, signs=signs, probe=probe)


def outcomes(view):
    stories = records(view.events)
    for plan in tests(view, view.day-1):
        role = R.MEDIUM if plan["kind"] == "verify" else R.SEER
        replies = [(i, c.is_wolf) for i in plan["readers"] for c in stories.get(i, ())
                   if c.role == role and c.target == plan["probe"] and c.night == plan["day"]]
        live = [i for i in plan["readers"] if i in view.alive]
        clash = [(i, j) for i, sign in replies for j, report in plan["signs"] if sign != report]
        prefix = f"昨日の#{plan['number']}、"
        if not replies:
            note = ("判定役の候補が残らず照合できない。判定を仮定して進めるのはやめよう。" if not live
                    else f"席{live[0]}から予定の判定がまだない。結果を聞くまで結論は保留したい。")
        elif len({sign for _, sign in replies}) > 1:
            note = "判定が割れた。片方を真と決めず、各候補の過去の結果と照合しよう。"
        elif clash:
            i, j = clash[0]
            note = f"席{i}の霊能と席{j}の占いが矛盾。両方は真で通らない。どちらの結果を疑う？"
        elif plan["kind"] == "inspect":
            i, sign = replies[0]
            note = f"席{i}の報告は席{plan['probe']}" + ("●" if sign else "○") + "。占い師の真偽も含めて考えよう。"
        else:
            note = "霊能と占いの報告は一致。ただ、騙りでも結果を合わせることはできるよ。"
        yield dict(**plan, text=prefix+note, clash=clash, replies=replies)


def dispute(view):
    for item in outcomes(view):
        for i, j in item["clash"]:
            if i != j and {i, j} <= view.alive:
                return i, j
    return None
