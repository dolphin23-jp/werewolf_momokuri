"""Plan and remember a vote using only the acting seat's information."""

from collections import Counter
from dataclasses import dataclass

from .events import Ballot, DialogueKind as K, Speech, VoteMemory
from .roles import Role
from .claims import records
from .version import coordinated, advanced, integrated
from .positions import pledge, positions
from ._tactics import FoxPlan, fox_plan


VILLAGE = {Role.SEER, Role.MEDIUM, Role.HUNTER, Role.MAGICIAN, Role.VILLAGER, Role.NOBLE}


def declarations(view):
    return positions(view.events, view.day)


def firm(event):
    """A challenge or an answer about suspicions isn't a promise to vote."""
    if integrated.get():
        return pledge(event)
    if event.dialogue:
        return event.dialogue.kind in (K.AGREE, K.VOTE, K.NOMINATE, K.FOLLOW, K.COUNTER, K.PP)
    return not event.reason and any(s in event.text for s in ('吊りたい', '投票したい', '入れたい',
                                                              '票を合わせ', '吊ろう', '投票する'))


def definite(view, belief, risks, plan):
    """Never turn a weighted suspicion into a hard restriction."""
    if dict(view.known_roles)[view.seat] not in VILLAGE:
        return frozenset()
    roles = {i: belief.possible_roles(i) for i in view.alive - {view.seat}}
    foxes = {i for i, cards in roles.items() if cards == {Role.FOX}}
    wolves = {i for i, cards in roles.items() if cards == {Role.WOLF}}
    if foxes and (not wolves or any(risks[t].fox_win > 0 for t in wolves)):
        return frozenset(foxes)
    if plan or not wolves:
        return frozenset()
    return frozenset(t for t in wolves if risks[t].fox_win == 0)


@dataclass(frozen=True)
class BallotGuide:
    certain: frozenset[int]
    plan: FoxPlan | None
    joint: int | None

    def accepts(self, target):
        if self.joint is not None:
            return target == self.joint
        if self.certain:
            return target in self.certain
        return not self.plan or target != self.plan.hold


def guide(view, belief, risks=None):
    """Coordinate public proposals and private votes without publishing private proofs."""
    from ._council import council
    from .discovery import TOWN
    role = dict(view.known_roles)[view.seat]
    risks = risks if risks is not None else belief.execution_risks()
    plan = (fox_plan(belief, voter=view.seat, risks=risks)
            if role not in (Role.FOX, Role.BAT) else None)
    certain = definite(view, belief, risks, plan)
    joint = None
    if view.round == 1 and role in TOWN:
        line = council(view)
        if line:
            joint = line.ballot_target(view.seat, view.alive, view.round)
    return BallotGuide(certain, plan, joint)


def previous_votes(view, target):
    return [dict(e.votes)[target] for e in view.events if isinstance(e, Ballot)
            and e.day == view.day - 1 and target in dict(e.votes)]


def comparison(view, target):
    """A public observation, never a claim about another player's motive."""
    votes = previous_votes(view, target)
    if not votes:
        return ''
    proposed = next((e.nomination for e in reversed(view.events)
                     if isinstance(e, Speech) and e.day == view.day - 1 and e.actor == target
                     and e.nomination is not None), None)
    if coordinated.get():
        call = positions(view.events, view.day-1).get(target)
        proposed = call.nomination if call else None
    if proposed is not None and proposed != votes[0]:
        return f'昨日、席{target}は席{proposed}を挙げたのに初票は席{votes[0]}。'
    if len(set(votes)) > 1:
        return f'昨日の再投票で席{target}は席{votes[0]}から席{votes[-1]}に変えた。' if votes[0] != votes[-1] else (
            f'昨日、席{target}は一度票を変えてから席{votes[-1]}に戻してる。')
    return f'昨日の席{target}の票は席{votes[-1]}だった。'


def shortlist(view, belief):
    """Make a tentative comparison including fox risk. Abstain on a blank slate."""
    actor = view.seat
    role = dict(view.known_roles)[actor]
    risks = belief.execution_risks()
    candidates = view.alive - {actor}
    pack = {i for i, r in view.known_roles if r is Role.WOLF}
    if role in (Role.WOLF, Role.SPY):
        candidates = candidates - pack
    if integrated.get() and role in VILLAGE:
        advice = guide(view, belief, risks)
        # A fallback answer should not volunteer an unannounced private result.
        candidates = {i for i in candidates if advice.accepts(i)}
        if advice.certain and advice.joint is None:
            public_black = {c.target for c in records(view.events).get(actor, ()) if c.is_wolf}
            candidates &= public_black
    if not candidates:
        return None
    calls = declarations(view)
    counts = Counter(e.nomination for e in calls.values())
    def score(i):
        wolf = belief.probability({i: Role.WOLF})
        fox = belief.probability({i: Role.FOX})
        if role in (Role.WOLF, Role.SPY, Role.MADMAN):
            return fox - wolf + .12 * counts[i] - risks[i].fox_win
        if role is Role.FOX:
            return risks[i].fox_win + wolf
        return wolf + fox + .04 * counts[i] - 2 * risks[i].fox_win
    scores = {i: score(i) for i in sorted(candidates)}
    if max(scores.values()) - min(scores.values()) < .01 and len(view.alive) > 3:
        return None
    # Equal evidence shouldn't always single out the lowest numbered seat.
    return max(scores, key=lambda i: (scores[i], (actor - i) % 10))


def rationale(view, target):
    """Explain a tentative preference with checkable facts from the table."""
    calls = declarations(view)
    if target in calls and calls[target].nomination == view.seat:
        return f'席{target}は私を推してる。どの発言が決め手だったか聞きたい。'
    fact = comparison(view, target)
    if fact:
        return fact + ('再投票で票を変えた理由を聞きたい。' if len(set(previous_votes(view, target))) > 1
                       else 'なぜそこを選んだのか聞きたい。')
    voters = [i for i, e in calls.items() if e.nomination == target and i != view.seat]
    if voters:
        return f'席{voters[0]}の提案に対する席{target}の言い分を聞きたい。'
    return 'まだ仮の候補だよ。今日の吊り先をどう考えているか聞きたい。'


def remember(view, target, criterion, ranking, avoid, plan):
    """Freeze the motive now. Do not reconstruct it from tomorrow's information."""
    actor = view.seat
    role = dict(view.known_roles)[actor]
    calls = declarations(view)
    proposal = calls[actor].nomination if actor in calls else None
    previous = next((dict(e.votes) for e in reversed(view.events)
                     if isinstance(e, Ballot) and e.day == view.day), {})
    tally = Counter(previous.values())
    supporters = [i for i, e in calls.items() if e.nomination == target and i != actor]
    reports = [e.actor for e in view.events if isinstance(e, Speech) and e.day == view.day
               and e.claim and e.claim.target == target and e.claim.is_wolf]
    leading = bool(tally and tally[target] == max(tally.values()))
    if leading:
        evidence = f'直前の開票で席{target}は最多の{tally[target]}票だった。'
    elif reports:
        evidence = f'席{reports[-1]}が席{target}に●を出していた。'
    elif supporters:
        evidence = f'席{supporters[0]}も席{target}を挙げていた。'
    else:
        evidence = ''
    why = {
        'council': '全員の申告と公開結果から内訳を絞り、村の提案に合わせた。',
        'partner': '仲間からの投票依頼に賛成したため、約束した初票を合わせた。',
        'rally': '仲間の処刑を避けるため、第三者の支持がある対抗候補に票を集めた。',
        'certain': '内訳を絞った結果、確定した人外を優先。',
        'commitment': '勝ち筋が近く、自分の提案を優先。',
        'draw': '勝ち筋が近く、引き分けを残せる方を優先。',
        'team': '個人の勝ち筋が近く、陣営の勝ちを優先。',
        'win': '個人勝利の見込みを優先。',
        'forced': '戦術上の候補を絞り込んだ。',
        'tie': '差がつかず同評価の候補から選択。',
        'priority': '予測結果で差がつかず、役職ごとの優先度で選択。',
    }.get(criterion, '局面に応じて候補を絞り込んだ。')
    if plan and target == plan.target:
        why = f'狐勝利を警戒し席{plan.hold}を残す。'
    elif avoid is not None and proposal == avoid:
        why = f'偽装対立の相手である席{avoid}の処刑を回避。'
    elif role is Role.WOLF and dict(view.known_roles).get(target) is Role.WOLF:
        why = '仲間への投票を選択。' + why
    elif proposal is not None and proposal != target:
        alternative = next(x for x in ranking if x.target == proposal)
        why += f' 自分の提案は推定勝率{alternative.win:.0%}、選択先は{ranking[0].win:.0%}。'

    # Cover stories may disguise self-interest, but must never forge a report.
    cover = role in (Role.WOLF, Role.SPY, Role.MADMAN, Role.FOX)
    if cover:
        reason = ('決着をつけたくて票を寄せたよ。' if leading else
                  'そこを重く見て狼を狙ったよ。' if evidence else
                  '発言だけでは白と置けず、潜伏狼を疑ったよ。')
    elif plan and target == plan.target:
        reason = '最後の狼を先に吊って狐が勝つのを避けたかった。'
    elif criterion == 'council':
        reason = 'みんなのCOと残りの配役を照らし合わせて票を集めたよ。'
    elif criterion == 'certain':
        reason = '他の候補より人外と判断できる材料が強かった。'
    elif criterion == 'draw':
        reason = '負けを避けて、引き分けも残せる方を選んだよ。'
    elif criterion == 'commitment':
        reason = '他の候補に変えるほどの差がなく、提案を貫いたよ。'
    elif criterion == 'tie':
        reason = '他の候補とも差がつかなかった。最後は迷って選んだよ。'
    elif criterion == 'priority' and role in VILLAGE:
        reason = '勝ち筋を比べても差が小さく、人外の可能性と狐勝ちの危険を比べたよ。' if view.variant != 'B' else (
            '勝ち筋に差がつかず、狼の可能性とそれまでの議論を重視したよ。')
    else:
        reason = '他の候補を吊った後の展開と比べて、こちらの方が勝ち筋を残せると見たよ。'
    if advanced.get():
        own = records(view.events).get(actor, ())
        reading = next((c for c in reversed(own) if c.role is Role.SEER and c.target == target), None)
        if reading and reading.is_wolf is False:
            evidence = f"私が席{target}に出した判定は○だよ。"
            if leading:
                reason = "同票を続けるより、最多票の候補から決着を選んだよ。"
            elif view.variant == "F":
                reason = "それでも狂人やスパイの可能性は残ると考えたよ。"
            else:
                reason = "それでも狂人の可能性は残ると考えたよ。"
        elif reading and reading.is_wolf:
            evidence, reason = f"私の占いで席{target}が●だった。", "その結果を優先したよ。"
        elif criterion == "rally":
            reason = "私だけで押すより、既にほかの人も挙げた候補に票を集めたかった。"
    return VoteMemory(view.day, view.round, target, proposal, why, evidence + reason, cover)
