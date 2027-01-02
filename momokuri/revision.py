"""Revisit an earlier inference without injecting the conclusion as fresh evidence."""
from dataclasses import dataclass
from math import log2

from .claims import NAMES, records
from .events import Action, Ability, Ballot, Dawn, Speech
from .positions import ledger
from .roles import Role as R


@dataclass(frozen=True)
class Basis:
    day: int
    number: int
    actor: int
    role: R
    target: int | None
    black: bool | None
    active: bool


def trace(view, number):
    """Return the original public sources and whether each survived unchanged.

    A new witness cannot retroactively become a premise of an old argument.
    """
    counts = {}
    sources = {}
    events = view.events
    for index, e in enumerate(events):
        if not isinstance(e, Speech):
            continue
        counts[e.day] = counts.get(e.day, 0) + 1
        if e.day == view.day and counts[e.day] == number:
            break
        c = e.claim
        if not c:
            continue
        current = sources.get(e.actor, {})
        if c.retract or (current and next(iter(current)).role != c.role):
            sources.pop(e.actor, None)
        if not c.retract:
            sources.setdefault(e.actor, {}).setdefault(c, (e.day, counts[e.day]))
    else:
        return ()
    a = e.argument
    if not a:
        return ()
    result = []
    for actor, entries in sources.items():
        for c, (day, n) in entries.items():
            if a.kind == "verify":
                if c.role is R.MEDIUM:
                    if actor == a.target or actor not in view.alive:
                        continue
                elif c.role is not R.SEER or c.target != a.target:
                    continue
            elif a.kind == "preserve":
                if actor != a.alternative:
                    continue
            elif a.kind == "inspect":
                if actor != a.witness or c.role is not R.SEER:
                    continue
            else:
                continue
            active = not any(isinstance(x, Speech) and x.actor == actor and x.claim
                             and (x.claim.retract or x.claim.role != c.role)
                             for x in events[index+1:])
            result.append(Basis(day, n, actor, c.role, c.target, c.is_wolf, active))
    return tuple(result)


def invalid(view, number, belief=None):
    """A test needs at least one original reader. Every cited verdict must remain."""
    e = ledger(view.events, view.day).speeches[number-1]
    if not e.argument or e.argument.kind not in ("verify", "preserve", "inspect"):
        return None
    basis = trace(view, number)
    for b in basis:
        if not b.active and not (b.role is R.MEDIUM and e.argument.kind == "verify"):
            return f"{b.day}日目#{b.number}の席{b.actor}の申告が撤回・変更された"
    readers = {b.actor for b in basis if b.active and b.role is R.MEDIUM}
    if e.argument.kind == "verify" and not readers:
        return "提案時に見込んだ霊能候補が残っていない"
    if belief is not None:
        possible = {i for i in readers if belief.story_possible(i)}
        if view.seat in readers and dict(view.known_roles).get(view.seat) is R.MEDIUM:
            possible.add(view.seat)
        if e.argument.kind == "verify" and not possible:
            return "自分の確定情報と両立する元の霊能候補がいない"
        for b in basis:
            if (b.actor != view.seat and e.argument.kind in ("preserve", "inspect")
                    and not belief.story_possible(b.actor)):
                return f"席{b.actor}の申告全体は自分の確定情報と両立しない"
    return None


def vote_basis(view, actor, belief=None):
    """Release a promise grounded in an explicit, now unsupported black report."""
    book = ledger(view.events, view.day)
    n = dict(book.votes).get(actor)
    if not n:
        return None
    e = book.speeches[n-1]
    source = e.trust
    if source is None:
        return None
    index = [k for k, x in enumerate(view.events)
             if isinstance(x, Speech) and x.day == view.day][n-1]
    previous = records(view.events[:index]).get(source, ())
    if not any(c.is_wolf and c.target == e.nomination and c.role is R.SEER for c in previous):
        return None
    if any(isinstance(x, Speech) and x.actor == source and x.claim
           and (x.claim.retract or x.claim.role is not R.SEER) for x in view.events[index+1:]):
        return f"席{source}が占いの申告を撤回・変更した"
    if belief is not None and not belief.story_possible(source):
        return f"席{source}の占いが自分の確定情報と両立しない"
    return None


def _entropy(p):
    return -p*log2(p)-(1-p)*log2(1-p) if 0 < p < 1 else 0.


def experiments(view, belief, candidates):
    """Information in a truthful black/white result about one whole CO story.

    Max, not sum, across witnesses: correlated claims are not independent tests.
    """
    if view.day < 2:
        return {}
    stories = [(i, p) for i, p in belief.credibility().items()
               if i in view.alive and 0 < p < 1]
    results = {}
    for target in sorted(candidates):
        p = belief.probability({target: R.WOLF})
        if not 0 < p < 1:
            continue
        for actor, prior in stories:
            joint = belief.story_and_wolf(actor, target)
            black = min(1., max(0., joint/p))
            white = min(1., max(0., (prior-joint)/(1-p)))
            bits = _entropy(prior) - p*_entropy(black) - (1-p)*_entropy(white)
            if bits > results.get(target, {}).get("bits", 1e-9):
                results[target] = dict(target=target, source=actor, prior=prior,
                                       black=black, white=white, bits=bits)
    return results


def snapshot(view, belief):
    """Small immutable-by-value estimates, sampled only at actual decision time."""
    stories = records(view.events)
    return dict(day=view.day, size=len(view.events),
                wolves={i: belief.probability({i: R.WOLF}) for i in sorted(view.alive)},
                claims={i: dict(role=stories[i][-1].role, mass=p, feasible=belief.story_possible(i))
                        for i, p in belief.credibility().items()})


def compare(view, before, after):
    """Explain changes between two decisions of the same seat. Never consult a final view."""
    claims = []
    for i, old in before["claims"].items():
        now = after["claims"].get(i)
        broken = any(isinstance(e, Speech) and e.actor == i and e.claim and
                     (e.claim.retract or e.claim.role != old["role"])
                     for e in view.events[before["size"]:])
        if not now or broken:
            reason = "撤回・役職変更。元の申告は失効"
        elif old["feasible"] and not now["feasible"]:
            reason = "現在の申告全体は確定情報と矛盾"
        elif abs(now["mass"]-old["mass"]) > 1e-6:
            reason = "申告全体の整合度を再計算"
        else:
            continue
        claims.append(dict(actor=i, role=NAMES[old["role"]], before=old["mass"],
                           after=None if broken or not now else now["mass"], reason=reason))
    suspects = [dict(actor=i, before=before["wolves"][i], after=p)
                for i, p in after["wolves"].items() if i in before["wolves"] and i != view.seat
                and abs(p-before["wolves"][i]) > 1e-6]
    suspects.sort(key=lambda r: -abs(r["before"]-r["after"]))
    facts = []
    for e in view.events[before["size"]:]:
        if isinstance(e, Speech) and e.claim:
            facts.append(f"席{e.actor}　{e.text}")
        if isinstance(e, Dawn):
            missing = "、".join(f"席{i}" for i in e.missing)
            facts.append("朝の不在者　" + (missing or "なし"))
            if e.revived is not None:
                facts.append(f"席{e.revived}が復活")
        if isinstance(e, Ballot) and e.executed is not None:
            facts.append(f"席{e.executed}が処刑")
    for e in view.private:
        if isinstance(e, Action) and e.night >= before["day"] and e.ability in (Ability.DIVINE, Ability.MEDIUM):
            facts.append(f"自分の判定　席{e.target}は" + ("●" if e.is_wolf else "○"))
    return dict(day=before["day"], claims=claims, suspects=suspects, facts=facts)
