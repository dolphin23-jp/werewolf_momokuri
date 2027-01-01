"""Seat-local coalition and personality signals for close decisions."""
from collections import Counter
from .events import Ballot, Speech, DialogueKind
from .roles import Role

# Particular concerns, never evidence of a role.
STYLES = ("調停", "共感", "追及", "慎重", "検証", "決断", "洞察", "独立", "観察", "揺さぶり")


def coalition(view, belief, risks, board, staging):
    actor = view.seat
    role = dict(view.known_roles)[actor]
    if role not in (Role.WOLF, Role.MADMAN, Role.SPY):
        return {}
    pack = {i for i, r in view.known_roles if r is Role.WOLF and i in view.alive}
    if role is Role.SPY and len(view.alive) <= 2 * len(pack) + 2:
        return {}
    calls = {}
    accepted = {}
    for e in view.events:
        if isinstance(e, Speech) and e.day == view.day and e.nomination is not None:
            calls[e.actor] = e.nomination
            if e.dialogue and e.dialogue.kind is DialogueKind.AGREE:
                accepted[e.actor] = e.dialogue.to
            else:
                accepted.pop(e.actor, None)
    if not calls:
        return {}
    front = set()
    if view.round > 1:
        last = next((e for e in reversed(view.events) if isinstance(e, Ballot) and e.day == view.day), None)
        if last:
            counts = Counter(t for _, t in last.votes)
            front = {t for t in counts if counts[t] == max(counts.values())}
            calls = dict(last.votes)
            accepted.clear()
    scores = Counter()
    for i, t in calls.items():
        if i == actor or i not in view.alive or t in pack or t == actor or t not in view.alive:
            continue
        if front and t not in front:
            continue
        if risks[t].fox_win >= .30 or belief.probability({t: Role.WOLF}) >= .34:
            continue
        if role is Role.MADMAN:
            likelihood = belief.probability({i: Role.WOLF})
            if likelihood >= .45:
                scores[t] += likelihood
        elif i in pack:
            scores[t] += 1
        elif accepted.get(i) == actor:
            scores[t] += .55
    if not scores:
        return {}
    # A staged accusation need not bind either wolf to a sacrifice.
    if role is Role.WOLF and calls.get(actor) in pack and actor not in staging and not front:
        return {}
    target = max(sorted(scores), key=lambda t: (scores[t], board.pressure[t]))
    reason = ("直前の開票" if front else "今日の提案") + "から、"
    reason += "狼候補と" if role is Role.MADMAN else "仲間や賛同者と"
    return {target: (min(.95, .62 * scores[target]), reason + f"席{target}に票を集められそう。")}


def temperament(view, target, board, belief):
    """Small tie-breaker from the current public conversation and earlier ballots."""
    calls = {}
    prior = {}
    shifts = set()
    for e in view.events:
        if isinstance(e, Speech) and e.day == view.day and e.nomination is not None:
            calls[e.actor] = e.nomination
        if isinstance(e, Ballot):
            if e.round > 1:
                shifts.update(i for i, t in e.votes if i in prior and prior[i] != t)
            prior = dict(e.votes)
    if not calls:
        return 0, ""
    actor = view.seat
    count = sum(t == target for i, t in calls.items() if i != actor)
    if actor == 0 and count >= 2:
        return .10, "複数の候補を一本化したい。"
    if actor == 1 and target in calls and calls[target] in calls and calls[calls[target]] == target:
        return -.08, "疑い合う二人の言い分をもう少し聞きたい。"
    if actor == 2 and calls.get(target) == actor:
        return .12, "自分を推した相手の狙いを警戒。"
    if actor == 3 and len(calls) >= 2 and target not in calls:
        return -.07, "まだ候補を挙げていない相手は判断を保留。"
    if actor == 4 and target in shifts:
        return .12, "再投票で票を変えた点を重視。"
    if actor == 5 and count and board.pressure[target] >= 2:
        return .11, "票がまとまりそうな相手を優先。"
    if actor == 6 and any(target in (r.actor, r.other) and r.points > 0 for r in belief.lines):
        return .11, "二人の間の不自然な連携を重視。"
    if actor == 7 and count >= 3:
        return -.08, "大勢が推す候補への便乗を避けたい。"
    if actor == 8 and target in prior and target in calls and prior[target] != calls[target]:
        return .07, "前回の票と今日の提案の違いに注目。"
    if actor == 9 and target in calls and count == 0:
        return .07, "誰からも疑われていない提案者を警戒。"
    return 0, ""
