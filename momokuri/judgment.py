"""Evaluate an argument from one listener's prefix. Never give these notes to a speaker."""
from dataclasses import dataclass, replace

from . import revision
from .version import skeptical, revising, planning, deliberating
from .continuation import exposure, motives
from .claims import records
from .events import Speech
from .roles import Role as R


# Provisional policy parameters, not calibrated estimates of intent.
PAIR_THRESHOLD = .20
WEAK_CASE = .12
PRIORITY_SCALE = .25
CROSS_CHECK = .35


@dataclass(frozen=True)
class Assessment:
    number: int
    speaker: int
    target: int
    other: int
    status: str
    reason: str
    interest: str
    intent: str
    delta: float


def interests(speaker, a, stories, belief):
    """A beneficiary is observable. An ulterior motive is a hypothesis."""
    t, other = a.target, a.alternative
    own = stories.get(speaker, ())
    if speaker == other:
        return "自分が処刑を免れる", "自己防衛と村への提案の両方があり得る"
    if own and any(c.target == other and c.is_wolf is False for c in own):
        return f"自分が○を出した席{other}を残す", "判定の擁護か、囲いの維持か"
    if own and t in stories and stories[t][-1].role == own[-1].role:
        return "同じ役を名乗る相手が減る", "対抗を排除して信用を得たい可能性"
    if any(c.target == speaker and c.is_wolf for c in stories.get(t, ())):
        return f"自分に●を出した席{t}を処刑", "告発への反撃かもしれない"
    if belief.probability({speaker: R.WOLF, other: R.WOLF}) > PAIR_THRESHOLD:
        return f"席{other}を残す", "両者が狼なら仲間を救う動機がある"
    return None, "意図は未確定"


def _sources(a, stories):
    if a.kind == "verify":
        return {(i, c) for i, cs in stories.items() for c in cs
                if c.role is R.SEER and c.target == a.target}
    if a.kind == "inspect":
        return {(a.witness, R.SEER)} if stories.get(a.witness, ()) and stories[a.witness][-1].role is R.SEER else set()
    if a.kind == "preserve" and a.alternative in stories:
        return {(a.alternative, stories[a.alternative][-1].role)}
    return set()


def assess(view, belief, board, number, speech):
    from .debate import scan_value
    a, speaker = speech.argument, speech.actor
    t, other = a.target, a.alternative
    left, right = board[t], board[other]
    stories = records(view.events)
    interest, intent = interests(speaker, a, stories, belief)

    pair = motives(speaker, a, belief) if planning.get() else None
    if pair:
        rescue, bus = pair
        intent += (f"。席{other}との両狼（仲間を救える）が{rescue:.1%}、"
                   f"席{t}との両狼（身内切りが可能）が{bus:.1%}。意図の確率ではない")

    recurring = None
    if deliberating.get() and pair and a.kind != "concede":
        from .deliberation import repeated_cover
        recurring = repeated_cover(view, speaker, a)
        if recurring:
            intent += "。" + recurring + "。一貫した推理か、継続的な擁護かを区別する"

    def result(status, why, delta=0.):
        return Assessment(number, speaker, t, other, status, why, interest or "直接の利害は不明", intent, delta)

    motive = None
    if skeptical.get() and a.kind != "concede":
        from .motivation import interest as public_interest
        motive = public_interest(view.events, view.day, speaker, a)
        if motive:
            intent += "。" + motive.fact + motive.rival
    if a.kind == "concede":
        return Assessment(number, speaker, t, other, "撤回",
                          f"提案者が#{a.reply_to}を取り下げた。元の案を支持材料から外す",
                          "進行案を撤回", "撤回理由は断定しない", 0.)
    if revising.get() and (reason := revision.invalid(view, number, belief)):
        return result("失効", reason)
    # Compare original premises with today's active stories. Re-claiming a
    # withdrawn role does not silently reinstate an old proposal.
    n = 0
    for index, e in enumerate(view.events):
        if isinstance(e, Speech) and e.day == view.day:
            n += 1
            if n == number:
                break
    old = records(view.events[:index])
    sources = _sources(a, old)
    if a.kind in ("verify", "preserve", "inspect"):
        withdrawn = {e.actor for e in view.events[index+1:]
                     if isinstance(e, Speech) and e.claim and e.actor in old
                     and (e.claim.retract or e.claim.role != old[e.actor][-1].role)}
        if not sources or not sources <= _sources(a, stories) or any(i in withdrawn for i, _ in sources):
            return result("失効", "根拠にした申告や判定が撤回・変更された")
    if a.kind == "pressure":
        return result("保留", "疑いや公表済みの判定だけでは、先に吊る利点が増えない")
    if t == view.seat:
        return result("反対", "自分を処刑する提案。自分の票には使えない")
    if not belief.possible_roles(t) & {R.WOLF, R.FOX, R.MADMAN, R.SPY}:
        return result("反対", "自分の確定情報では処刑先が狼・狐・狼の協力者のどれにもなれない")
    if left.fox_risk >= .30 and left.fox_risk >= right.fox_risk:
        return result("反対", "この順番は、もう一案以上に狐勝ちの危険が大きい")
    extra_value = 0.
    if a.kind == "inspect":
        if a.probe in (t, a.witness) or a.witness == t or a.probe not in view.alive:
            return result("失効", "提案通りに占えない")
        if any(c.target == a.probe for c in stories[a.witness]):
            return result("失効", "すでに同じ占い先の報告がある")
        if other not in (a.probe, a.witness):
            return result("保留", "どちらを処刑しても同じ占いができる。順番の根拠にはならない")
        gain = scan_value(belief, a) - right.scan
        why = "残す占い手順に別案以上の情報価値がある"
        weak = "別の占い先でも同程度以上の情報を期待できる"
    elif a.kind == "verify":
        if not any(i != t and i in view.alive and cs[-1].role is R.MEDIUM for i, cs in stories.items()):
            return result("失効", "処刑後に残る霊能候補がいない")
        # Another execution may also yield a reading. Only the extra
        # information or an additional cross-check can distinguish them.
        extra = not any(c.role is R.SEER and c.target == other for cs in stories.values() for c in cs)
        # Routes already value uncertain readings. Only the added link
        # to a prior report can reverse a close route comparison.
        additional = CROSS_CHECK*left.reading if extra else 0.
        gain = left.reading - right.reading + additional
        extra_value = PRIORITY_SCALE*min(additional, max(0., gain))
        why = "霊能が残れば占いとの照合に利点がある"
        weak = "判定済みの情報や別案と比べ、霊能の追加情報が乏しい"
    elif a.kind == "preserve":
        role = stories[other][-1].role
        if not belief.allows({other: role}):
            return result("反対", "自分の情報では残す候補が申告通りの役になれない")
        gain = right.loss - left.loss
        why = "能力を失う見込みがもう一案より低い"
        weak = "もう一方の能力を失う危険も同等以上にある"
    elif a.kind == "survive":
        gain = right.danger - left.danger
        why = f"次の投票前に村が負ける危険を{right.danger:.0%}から{left.danger:.0%}に抑える想定"
        weak = "自分の内訳では次の投票までの敗北リスクは下がらない"
    elif a.kind == "delay":
        gain = right.fox_risk - left.fox_risk
        why = "直後の狐勝ちの危険を下げられる"
        weak = "この順番で狐勝ちの危険は下がらない"
    else:
        return result("保留", "比較に使える根拠がない")
    if planning.get() and a.kind in ("verify", "inspect"):
        h = belief.horizon
        risk, alt = h.rows[t], h.rows[other]
        if risk.danger > alt.danger + 1e-8 and risk.win <= alt.win + 1e-8:
            return result("反対", f"夜に人間が一人減る想定で、村が次の投票前に負ける内訳は"
                          f"席{t}で{risk.danger:.0%}、席{other}で{alt.danger:.0%}。検証より生存を優先")
        if gain <= 1e-8 and (left.reading if a.kind == "verify" else scan_value(belief, a)) <= 1e-8:
            return result("保留", "通常の襲撃後に判定を次の吊りに使える見込みが乏しい")
        exposed = exposure(view, a)
        if len(exposed) == 1:
            why += f"。ただし席{exposed[0]}襲撃で判定を失う恐れがある"
    if gain <= 1e-8:
        return result("保留", weak)
    if left.value + extra_value < right.value - 1e-8:
        return result("反対", why + "が、処刑の損失まで比べると別案が優位")
    # Scrutinize interested advocacy when the premise rests on a claim.
    # Never discount a verifiable terminal risk because of its messenger.
    interested = interest is not None and a.kind not in ("delay", "survive")
    if (pair and a.kind in ("preserve", "verify", "inspect")
            and rescue > bus and gain < max(rescue-bus, WEAK_CASE if recurring else 0.)
            and left.value-right.value < WEAK_CASE):
        return result("保留", "仲間を残す誘導とも整合する。発言から独立した優位がない")
    if motive and a.kind in ("preserve", "verify", "inspect"):
        from .persuasion import conditional_board, independent_margin, Objection
        scenario = Objection("challenge", t, other, concern="motive", source=speaker)
        # A plausible alternative motive calls for a stress test, not a
        # suspicion bonus. Keep sound public actions available.
        stripped = conditional_board(view, scenario, belief)
        if independent_margin(stripped, a) < -1e-8:
            return result("保留", "提案者の申告と未取得の判定に頼らなければ別案が優位。"+motive.fact)
    if interested and gain < WEAK_CASE:
        return result("保留", "利害が重なり、独立に確認できる利点が小さい")
    if left.value < right.value:
        why += "。別案をわずかに上回るため見直した"
    return result("支持", why, PRIORITY_SCALE*min(1., gain))


def evaluate(view, belief, board, turns):
    latest = {e.actor: (n, e) for n, e in turns if e.actor != view.seat
              and e.argument.kind not in ("question", "challenge", "defend")}
    defended = {(e.actor, e.argument.reply_to): n for n, e in turns if e.argument.kind == "defend"}
    rows = []
    for n, e in sorted(latest.values()):
        row = assess(view, belief, board, n, e)
        reply = defended.get((e.actor, n))
        if not reply or row.status == "失効":
            rows.append(row)
            continue
        from .version import persuading
        from .persuasion import Objection, independent_margin, conditional_board
        objection = next((x.argument for k, x in reversed(turns) if n < k < reply
                          and x.argument.kind == "challenge" and x.argument.reply_to == n), None)
        if persuading.get() and isinstance(objection, Objection) and objection.concern in ("source", "honest", "motive"):
            alternative = conditional_board(view, objection, belief)
            mode = "申告の重みを外して" if objection.concern in ("source", "motive") else "申告を真と仮定して"
            note = f"#{reply}を席{objection.source}の{mode}再検討。"
            if alternative is None:
                row = replace(row, reason=note+"この仮定では評価できない。"+row.reason)
            elif independent_margin(alternative, e.argument) < 0:
                row = replace(row, status="保留" if row.delta else row.status,
                              reason=note+"別案が優位。元の評価は"+row.reason, delta=0.)
            else:
                row = replace(row, reason=note+"順番は劣らない。"+row.reason)
        elif e.argument.kind in ("verify", "inspect"):
            # Assess the fallback on this listener's own board, with no
            # information premium. The reply itself supplies no new evidence.
            from .deliberation import fallback_margin
            if fallback_margin(view, e.argument, board) < 0:
                note = f"#{reply}の再反論を検討。判定が聞けないと別案が優位。"
                row = replace(row, status="保留" if row.delta else row.status,
                              reason=note+row.reason, delta=0.)
            else:
                row = replace(row, reason=f"#{reply}も確認。追加判定なしでも順番は劣らない。"+row.reason)
        rows.append(row)
    return tuple(rows)


def priorities(rows):
    """Independent voices repeating one idea are not extra evidence."""
    out = {}
    for row in rows:
        if row.delta > 0:
            out[row.target] = max(out.get(row.target, 0.), row.delta)
    return out


def challenge(view, speech):
    """Public objections must be reproducible without the listener's card."""
    a = speech.argument
    t, other = a.target, a.alternative
    stories = records(view.events)
    if a.kind in ("defend", "concede"):
        return None
    if a.kind == "inspect" and other not in (a.witness, a.probe):
        return f"席{a.witness}が席{a.probe}を占うのはどちらを吊ってもできるよ。席{t}を先にする理由は？"
    if planning.get() and a.kind in ("verify", "inspect"):
        from .debate import public, public_margin
        tight, _ = public_margin(public(view))
        if tight >= .5:
            return (f"今夜一人減ると、狼以外を吊る余裕がないかもしれない。"
                    f"席{other}より席{t}が狼だと思う根拠は？")
        readers = exposure(view, a)
        if len(readers) == 1:
            return (f"席{readers[0]}が今夜噛まれたら判定は聞けないよ。"
                    f"それでも席{other}より席{t}を先に吊る理由は？")
    if a.kind == "pressure" and speech.actor == other:
        return f"席{other}自身が吊りを逃れられる案だよね。席{t}のどの発言を疑ったの？"
    if a.kind == "pressure" and any(c.target == other and c.is_wolf is False for c in stories.get(speech.actor, ())):
        return f"席{other}は席{speech.actor}の○だね。その判定を前提にしなくても席{t}が怪しい理由は？"
    if a.kind == "preserve" and stories.get(t) and stories.get(other) and stories[t][-1].role == stories[other][-1].role:
        return f"席{t}も同じ役を名乗ってる。席{other}の方を真と見る根拠を教えて。"
    if a.kind == "pressure" and not any(c.target == t and c.is_wolf for cs in stories.values() for c in cs):
        return f"席{t}を疑うのは分かった。席{other}を先に吊る案と比べて何が有利になる？"
    return None


def speech_merit(view, a, private, audience):
    """Is there a defensible public case for the intended outcome?
    Only the public board approximates the audience. No other seat's view.
    """
    t, other = a.target, a.alternative
    left, right = audience[t], audience[other]
    if a.kind == "survive":
        return max(0., right.danger-left.danger)
    if a.kind == "inspect":
        if other not in (a.witness, a.probe):
            return 0.
        return max(0., left.scan - right.scan)
    if a.kind == "preserve":
        return max(0., right.loss - left.loss)
    if a.kind == "verify":
        return left.reading
    if a.kind == "delay":
        return max(0., right.fox_risk - left.fox_risk)
    if a.kind == "pressure":
        stories = records(view.events)
        black = any(c.target == t and c.is_wolf for cs in stories.values() for c in cs)
        if black:
            return .12*left.removal
        # A speaker under direct threat may seek a competing execution,
        # but a weak, unsupported suspicion need not consume another turn.
        if other == view.seat and (t in stories or private[t].removal > .35):
            return .025
    return 0.
