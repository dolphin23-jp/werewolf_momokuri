"""Choose one public role claim or report from a single seat's observations."""

from collections import Counter
from dataclasses import replace
from random import Random

from ._tactics import MIN_CREDIBILITY, fox_plan
from ._wolf import accused_partner, partner_reading
from .claims import Claim, records
from .events import (
    Ability, Action, Ballot, Dawn, Phase, ReasonKind, RebuttalKind, Speech, View, VoteReason, Whisper,
)
from .inference import Belief, Contradiction, infer
from .rebuttal import can_endorse, speeches
from .roles import Role
from .votes import describe, pivotal, vote_reasons


_ABILITY = {
    Role.SEER: Ability.DIVINE, Role.MEDIUM: Ability.MEDIUM,
    Role.HUNTER: Ability.GUARD, Role.MAGICIAN: Ability.REVIVE,
}
_BLUFF_RATE = {Role.MADMAN: 0.85, Role.SPY: 0.55, Role.FOX: 0.25}


def _cover(view, role, seed, threatened, seers):
    if role is Role.WOLF:
        plans = [w.fake_seer for w in view.private if isinstance(w, Whisper) and w.night == 1]
        if plans:
            actor = next((i for i in reversed(plans) if i is not None), None)
        else:
            pack = sorted(i for i, r in view.known_roles if r is Role.WOLF)
            actor = Random(f"pack:{seed}").choice(pack)
        return Role.SEER if view.seat == actor else None

    rng = Random(f"cover:{seed}:{view.seat}")
    if not threatened and rng.random() >= _BLUFF_RATE[role]:
        return None
    if view.variant != "A" and (seers >= 2 or rng.random() < 0.35):
        return Role.MEDIUM
    return Role.SEER


def _unreported(view, role, reported):
    """Find the earliest opportunity to act, including before death or revival."""
    alive = set(range(10))
    executed = None
    for event in view.events:
        if isinstance(event, Ballot) and event.executed is not None:
            executed = event.executed
            alive.remove(executed)
        elif isinstance(event, Dawn):
            night = event.day - 1
            if view.seat in alive and night not in reported:
                if role is Role.SEER:
                    return night, sorted(alive - {view.seat})
                if executed is not None:
                    return night, [executed]
            alive.difference_update(event.missing)
            if event.revived is not None:
                alive.add(event.revived)
            executed = None
    return None, []


def _bluff(view, role, history, seed):
    """Test the cover against public facts, with no actual private orders."""
    if role not in (Role.SEER, Role.MEDIUM):
        return None
    night, targets = _unreported(view, role, {c.night for c in history})
    if night is None and history:
        return None
    ability = _ABILITY[role]
    orders = tuple(Action(c.night, ability, c.target, c.is_wolf)
                   for c in history if c.night is not None)
    cover = replace(view, known_roles=((view.seat, role),), private=orders)

    def plausible(extra=()):
        try:
            infer(replace(cover, private=orders + extra), use_claims=False, use_votes=False)
            return True
        except Contradiction:
            return False

    if not plausible():
        return Claim(role, retract=True) if history else None
    if night is None:
        return Claim(role)

    rng = Random(f"report:{seed}:{view.seat}:{night}")
    allies = {i for i, card in view.known_roles if card is Role.WOLF}
    tested = {c.target for c in history}
    if role is Role.SEER and view.seat in allies:
        if allies.intersection(targets) - tested:
            plan = partner_reading(view, rng)
            if plan and plausible((Action(night, ability, *plan),)):
                return Claim(role, night, *plan)
        # Never reverse a planned verdict just to force a report on the partner.
        targets = [i for i in targets if i not in allies]
    rng.shuffle(targets)
    # Prefer a fresh, living target. Sometimes give a known ally a white result.
    defend = rng.random() < 0.35
    targets.sort(key=lambda i: (i in tested, i not in view.alive, defend and i not in allies))
    for target in targets:
        black = target not in allies and rng.random() < (0.25 if night == 1 else 0.45)
        for result in (black, not black):
            if plausible((Action(night, ability, target, result),)):
                return Claim(role, night, target, result)
    return None


def propose_claim(view: View, *, seed: int = 0) -> Claim | None:
    """Emit one new claim at a time. An explicit withdrawal ends the story."""
    if not isinstance(view, View) or view.seat is None or type(seed) is not int:
        raise ValueError("a seat-specific View and an integer seed are required")
    seat = view.seat
    if view.phase is not Phase.DAY or seat not in view.alive:
        return None
    role = dict(view.known_roles)[seat]
    ledger = records(view.events)
    history = ledger.pop(seat, ())
    if not history and any(isinstance(e, Speech) and e.actor == seat and e.claim
                           and e.claim.retract for e in view.events):
        return None
    others = Counter(claims[-1].role for claims in ledger.values())
    pressure = {c.target for claims in ledger.values() for c in claims if c.is_wolf}
    nominations = {(e.actor, e.nomination) for e in view.events
                   if isinstance(e, Speech) and e.day == view.day and e.nomination is not None}
    pressure.update(i for i, n in Counter(i for _, i in nominations).items() if n >= 2)

    if role is Role.WOLF or role in _BLUFF_RATE:
        cover = history[-1].role if history else _cover(
            view, role, seed, seat in pressure, others[Role.SEER],
        )
        return _bluff(view, cover, history, seed) if cover else None

    if role is Role.VILLAGER or (history and history[-1].role is not role):
        return None
    reported = {c.night for c in history}
    pending = [a for a in view.private if isinstance(a, Action)
               and a.ability is _ABILITY.get(role) and a.night not in reported]
    capacity = 2 if (role is Role.HUNTER and view.variant == "F") else 1
    reveal = seat in pressure or others[role] >= capacity
    if role is Role.SEER:
        # Without a hunter in B, hide an uneventful first white until challenged.
        reveal |= view.variant != "B" or view.day >= 3
        reveal |= any(a.is_wolf or a.target in pressure for a in pending)
    elif role is Role.MEDIUM:
        reveal |= bool(pending)
    elif role in (Role.HUNTER, Role.MAGICIAN):
        reveal |= len(view.alive) <= 5 and bool(pending)
        if role is Role.MAGICIAN:
            reveal |= any(isinstance(e, Dawn) and e.revived is not None for e in view.events)
    elif role in (Role.BAT, Role.NOBLE):
        reveal |= len(view.alive) <= 5 or seat == 0
    if not (history or reveal):
        return None
    if pending:
        action = pending[0]
        return Claim(role, action.night, action.target, action.is_wolf)
    return None if history else Claim(role)


def _argument(
    view: View, belief: Belief, targets: frozenset[int], pressure: Counter,
) -> VoteReason | None:
    """Choose something the speaker can substantiate in the public log."""
    cited = {e.reason.actor for e in view.events if isinstance(e, Speech)
             and e.day == view.day and e.reason is not None}
    if len(cited) >= 2:
        return None
    candidates = {}
    for reason in belief.vote_reasons:
        actor = reason.actor
        if (reason.day != view.day - 1 or actor not in targets
                or actor in cited or pressure[actor] >= 2):
            continue
        p = belief.distribution(actor)
        hostile = p[Role.WOLF] + p[Role.MADMAN] + p[Role.SPY] + p[Role.FOX]
        # A change of vote is common. Ask only when the voter's role is
        # already in doubt. Prioritize a direct conflict with their own CO.
        verdict = reason.kind in (ReasonKind.BLACK_DODGE, ReasonKind.WHITE_VOTE)
        if hostile < (0.30 if verdict else 0.45):
            continue
        candidates[reason] = (verdict, pivotal(reason, view.events), hostile)
    return max(candidates, key=candidates.get, default=None)


def propose_statement(view: View) -> VoteReason | tuple[int, str] | None:
    """Suggest one nomination, preserving the citation for a public challenge."""
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    seat = view.seat
    if view.phase is not Phase.DAY or seat not in view.alive:
        return None
    nominations = {e.actor: e.nomination for e in view.events if isinstance(e, Speech)
                   and e.day == view.day and e.nomination is not None}
    if seat in nominations:
        return None
    known = dict(view.known_roles)
    allies = {i for i, r in known.items() if r is Role.WOLF}
    targets = view.alive - {seat} - allies
    pressure = Counter(nominations.values())
    if (0 in targets and view.variant != "B" and known[seat] not in (Role.FOX, Role.BAT)
            and pressure[0] < 2 and any(isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing
                                        for e in view.events)):
        return 0, "初夜の襲撃先は席0固定。生きていた席0が狐だよ。先に吊ろう。"
    ledger = records(view.events)
    reads = {c.target: c.is_wolf for c in ledger.pop(seat, ()) if c.is_wolf is not None}
    reports = [(actor, c) for actor, history in ledger.items()
               for c in history if c.is_wolf is not None]
    partner = accused_partner(view)
    if partner is not None:
        return partner, f"私の●の席{partner}を吊りたい。"
    village = known[seat] not in (Role.WOLF, Role.MADMAN, Role.SPY, Role.FOX, Role.BAT)
    belief = None
    if village and view.day >= 3 and view.variant != "B":
        belief = infer(view)
        plan = fox_plan(belief, voter=seat)
        if plan:
            if pressure[plan.target] >= 2:
                return None
            return (plan.target,
                    f"席{plan.hold}が最後の狼かも。今日は残して、狐候補の席{plan.target}を吊りたい。")
    for actor, claim in reports:
        if actor in targets and claim.target == seat and claim.is_wolf:
            return actor, f"私に●を出した席{actor}は偽だよ。今日はここを吊りたい。"
    for target, black in reads.items():
        if black and target in targets:
            return target, f"私の●の席{target}を吊りたい。"
    for actor, claim in reports:
        if actor in targets and reads.get(claim.target) is not None and (
            reads[claim.target] != claim.is_wolf
        ):
            return actor, f"席{claim.target}の判定が私と逆だね。席{actor}に投票したい。"

    if view.day >= 3 and any(r.day == view.day - 1 for r in vote_reasons(view.events)):
        belief = belief or infer(view)
        # A claimed seer should not campaign against their own public white.
        eligible = frozenset(i for i in targets if reads.get(i) is not False)
        reason = _argument(view, belief, eligible, pressure)
        if reason is not None:
            return reason

    # A bystander can endorse a credible black report. Limit repetitions,
    # and avoid encouraging a village win when playing for the wolves.
    if known[seat] in (Role.WOLF, Role.MADMAN, Role.SPY):
        return None
    if not reports:
        return None
    belief = belief or infer(view)
    trust = belief.credibility()
    candidates = [(actor, c.target) for actor, c in reports if c.is_wolf and c.target in targets
                  and c.target not in reads and pressure[c.target] < 2 and trust[actor] >= MIN_CREDIBILITY]
    if candidates:
        chances = {i: belief.probability({i: Role.WOLF}) for _, i in candidates}
        target = max(chances, key=chances.get)
        if chances[target] > 0.45:
            speaker = max((actor for actor, i in candidates if i == target), key=trust.get)
            return target, f"席{speaker}の判定を信じる。●の席{target}に投票したい。"
    # Challenge an implausible claimant only when a wolf is a plausible
    # explanation. A false claim alone can also mean a madman or fox.
    rivals = [i for i, claims in ledger.items() if claims[-1].role is Role.SEER
              and i in targets and pressure[i] < 2 and trust[i] < 0.1]
    if rivals:
        wolf = max(rivals, key=lambda i: belief.probability({i: Role.WOLF}))
        if belief.probability({wolf: Role.WOLF}) > 0.45:
            return wolf, f"席{wolf}の占い結果は信じにくい。狼の騙りを疑っているよ。"
    return None


def propose_nomination(view: View) -> tuple[int, str] | None:
    """Convenience form for clients that only need a target and public text."""
    proposal = propose_statement(view)
    if isinstance(proposal, VoteReason):
        return proposal.actor, describe(proposal, view.events)
    return proposal


def propose_reaction(view: View) -> str | None:
    """Voice a material change of mind immediately after another seat's reply."""
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    if view.phase is not Phase.DAY or view.seat not in view.alive or not view.events:
        return None
    event = view.events[-1]
    if not isinstance(event, Speech) or not event.rebuttal:
        return None
    reply = event.rebuttal
    question = speeches(view.events, event.day)[reply.reply_to - 1]
    if (view.seat in (question.actor, event.actor, reply.source)
            or (question.reason and view.seat in (question.reason.target, question.reason.other))
            or reply.kind in (RebuttalKind.CHANGE, RebuttalKind.BREAK_TIE)):
        return None
    after = infer(view)
    assessment = next((a for a in after.assessments if a.actor == event.actor
                       and a.day == event.day and a.reply == reply), None)
    if not assessment or not assessment.points:
        return None
    before = infer(replace(view, events=view.events[:-1], minutes=view.minutes + event.minutes))
    actor = event.actor
    if reply.kind in (RebuttalKind.WHITE_REPORT, RebuttalKind.MEDIUM_REPORT):
        roles = (Role.WOLF,)
        subject = f"席{actor}が狼という見方"
    else:
        roles = (Role.WOLF, Role.SPY, Role.MADMAN, Role.FOX)
        subject = f"席{actor}への疑い"
    left, right = before.distribution(actor), after.distribution(actor)
    shift = sum(right[r] - left[r] for r in roles)
    if abs(shift) < 0.025 or shift * assessment.points <= 0:
        return None
    ledger = records(view.events)
    for c in ledger.get(view.seat, ()):
        if c.target == actor and c.is_wolf is not None and c.is_wolf != (shift > 0):
            return None
    if reply.kind is RebuttalKind.CONTESTED:
        detail = (f"席{reply.source}の騙りを疑うのは分かる。" if shift < 0 else
                  f"席{reply.source}の報告を私は信用してる。そこを吊りに行ったのは気になるね。")
        if shift > 0 and not can_endorse(view.variant, ledger, view.seat, reply.source):
            return None
    elif reply.kind is RebuttalKind.OPENING_FOX:
        detail = "初夜を生き延びた席0を先に吊るのは納得だよ。"
    elif reply.source is not None:
        if shift < 0 and not can_endorse(view.variant, ledger, view.seat, reply.source):
            return None
        detail = (f"席{reply.source}の報告は私も信用してる。" if shift < 0 else
                  f"その説明は席{reply.source}の報告頼みだね。私はそこを信用できない。")
    elif reply.kind is RebuttalKind.LAST_WOLF:
        detail = ("あの時点なら狐を警戒するのも分かる。" if shift < 0 else
                  "あそこで最後の狼を吊って狐が勝つ展開は考えにくいな。")
    elif reply.kind is RebuttalKind.NON_WOLF:
        target = question.reason.target
        detail = (f"席{target}が狼の味方という読みは分かる。" if shift < 0 else
                  f"席{target}が狼の味方というのは、私には考えにくいな。")
    else:
        detail = f"確かに第{reply.round}回の票はその説明と合うね。"
    return detail + (subject + "は少し弱まったよ。" if shift < 0 else subject + "が強まったよ。")
