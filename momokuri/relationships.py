"""Directional, bounded social estimates. Never write these scores back to infer()."""
from dataclasses import asdict, dataclass
from functools import lru_cache

from .claims import records
from .events import Ballot, DialogueKind as K, Phase, Speech, View
from .positions import pledge, positions
from .roles import Role
from .version import deliberating, coordinated, audited, revising


@dataclass(frozen=True)
class Trust:
    # Only village and claim use role probabilities. None means no observation.
    village: float
    claim: float | None
    reasoning: float | None
    candor: float | None
    consistency: float | None
    leadership: float | None
    cooperation: float | None
    evidence: tuple[str, ...]

    def weight(self):
        # Follow-through can change the weight of a public recommendation,
        # never the truth of a role claim or the set of feasible deals.
        return sum((v-.5)*w for v, w in (
            (self.reasoning, .24), (self.consistency, .24), (self.candor, .12),
            (self.cooperation, .08)) if v is not None)


@dataclass(frozen=True)
class Reading:
    other: int
    trust: Trust             # How I assess this speaker
    perceived: Trust         # How I think this speaker assesses me
    proposal: int | None
    committed: bool
    likely_vote: int | None
    vote_share: float
    vote_for_me: float
    suspicion_of_me: float

    def summary(self):
        return asdict(self)


def _score(values):
    # Symmetric prior, bounded influence per observation. Never convert
    # absence of speech or an unanswered request into adverse evidence.
    if not values:
        return None
    return round(.5 + .5*sum(values)/(2+len(values)), 3)


@lru_cache(maxsize=48)
def _history(events, revision):
    """Public history only. One sample per day, speaker and signal."""
    revised = revision[0]
    samples = {}
    calls = {}
    today = []
    last_day = None
    for e in events:
        if isinstance(e, Speech):
            if e.day != last_day:
                calls, today, last_day = {}, [], e.day
            today.append(e)
            if e.nomination is not None:
                calls[e.actor] = e
            if e.reason or e.cites:
                samples[e.day, e.actor, "reasoning", None] = (1, "投票や提案を引用")
            msg = e.dialogue
            if msg and msg.reply_to and 0 < msg.reply_to < len(today):
                source = today[msg.reply_to-1]
                if (source.actor == msg.to and source.dialogue and source.dialogue.to == e.actor
                        and msg.kind != K.REFUSE):
                    samples[e.day, e.actor, "cooperation", msg.to] = (1, f"席{msg.to}の問いや依頼に応答")
            if e.claim and e.claim.retract:
                samples[e.day, e.actor, "candor", None] = (-1, "役職の申告を撤回")
        elif isinstance(e, Ballot) and e.round == 1 and e.day == last_day:
            if revised:
                calls = positions(today, e.day)
            cast = dict(e.votes)
            for actor, call in calls.items():
                if actor not in cast or not pledge(call):
                    continue
                t = call.nomination
                kept = cast[actor] == t
                note = f"席{t}への宣言と初票が" + ("一致" if kept else "不一致")
                if not kept and len(revision) > 2 and revision[2]:
                    from .events import VoteReason, ReasonKind
                    from .votes import intervention
                    reason = VoteReason(ReasonKind.MISMATCH, e.day, 1, actor, cast[actor], t)
                    if intervention(reason, events):
                        continue
                samples[e.day, actor, "consistency", None] = (1 if kept else -1, note)
            # Only explicit later adoption and the follower's ballot count.
            # A popular target alone says nothing about who led the vote.
            for index, reply in enumerate(today):
                msg = reply.dialogue
                if not msg or msg.kind not in (K.AGREE, K.FOLLOW) or reply.nomination is None:
                    continue
                source = positions(today[:index], e.day).get(msg.to)
                if (source and source.nomination == reply.nomination
                        and cast.get(reply.actor) == reply.nomination):
                    samples[e.day, msg.to, "leadership", None] = (1, "他席が賛同して初票も一致")
    return tuple((*key, *value) for key, value in samples.items())


def _assess(listener, speaker, village, claim, history, checks):
    values, notes = {}, []
    for day, actor, axis, recipient, sign, note in history:
        if actor == speaker and recipient in (None, listener):
            values.setdefault(axis, {})[day] = sign
            notes.append(f"{day}日目　{note}")
    for day, sign, note in checks:
        values.setdefault("candor", {})[day] = sign
        notes.append(f"{day}日目　{note}")
    scores = [_score(tuple(values.get(k, {}).values())) for k in
              ("reasoning", "candor", "consistency", "leadership", "cooperation")]
    return Trust(round(village, 4), None if claim is None else round(claim, 4),
                 *scores, tuple(notes))


def _checks(view, belief):
    """Grade reports against independently forced facts, not weighted hunches."""
    result = {}
    current = records(view.events)
    retired = {}
    if revising.get():
        for e in view.events:
            if (isinstance(e, Speech) and e.claim and e.claim.is_wolf is not None
                    and e.claim not in current.get(e.actor, ())):
                retired.setdefault(e.actor, set()).add(e.claim)
    for actor in dict.fromkeys((*current, *retired)):
        claims = current.get(actor, ())
        if actor == view.seat:
            continue
        checks = {}
        for c in claims:
            if c.is_wolf is None:
                continue
            possible = belief.possible_roles(c.target)
            if Role.WOLF in possible and len(possible) > 1:
                continue
            matches = c.is_wolf == (possible == {Role.WOLF})
            note = f"席{c.target}への判定が確定情報と" + ("一致" if matches else "矛盾")
            if not matches or c.night not in checks:
                checks[c.night] = (1 if matches else -1, note)
        # A retraction cancels the report, not the historical record.
        for c in sorted(retired.get(actor, ()), key=lambda c: (c.night, c.target, c.is_wolf)):
            possible = belief.possible_roles(c.target)
            if (c.is_wolf and Role.WOLF not in possible) or (not c.is_wolf and possible == {Role.WOLF}):
                checks[c.night] = (-1, f"撤回・変更前の席{c.target}への判定が確定情報と矛盾")
        result[actor] = tuple((night, sign, note) for night, (sign, note) in checks.items())
    return result


def understand(view: View):
    """One level of perspective taking. Others never see this seat's private facts."""
    from .inference import infer
    from .perspective import perspective
    if (not isinstance(view, View) or view.seat not in view.alive or view.outcome is not None
            or view.phase is Phase.ENDED):
        raise ValueError("a living seat before reveal is required")
    return _understand(view, infer(view), perspective(view))


def _understand(view, belief, board):
    """Reuse the exact two estimates already computed for this decision."""
    me = view.seat
    history = _history(tuple(e for e in view.events if isinstance(e, (Speech, Ballot))), (audited.get(), coordinated.get(), deliberating.get()))
    calls = positions(view.events, view.day)
    checks = _checks(view, belief)
    trust = belief.credibility()
    known = dict(view.known_roles)
    own_claims = records(view.events).get(me)
    rows = []
    for observer in board.observers:
        i = observer.seat
        if i == me:
            continue
        village = max(0., 1-belief.hostility(i)-belief.probability({i: Role.BAT}))
        mine = _assess(me, i, village, trust.get(i), history, checks.get(i, ()))
        village_read, claim = observer.village[me], observer.trust[me]
        suspicion = observer.suspicion[me]
        # Only fellow wolves have reciprocal knowledge. A spy knows the
        # wolves, but the wolves do not learn the spy's identity.
        if audited.get() and known[me] is Role.WOLF and known.get(i) is Role.WOLF:
            suspicion = 1.
            village_read = 0.
            claim = float(own_claims[-1].role is Role.WOLF) if own_claims else None
        theirs = _assess(i, me, village_read, claim, history, ())
        top = max(observer.votes)
        leaders = [j for j, p in enumerate(observer.votes) if abs(p-top) < 1e-9]
        call = calls.get(i)
        rows.append(Reading(i, mine, theirs, call.nomination if call else None,
                            bool(call and pledge(call)), leaders[0] if len(leaders) == 1 else None,
                            round(top, 4), round(observer.votes[me], 4),
                            round(suspicion, 4)))
    return tuple(rows)


def recommendations(readings):
    """A small tie-breaker, capped even if many people agree on one target."""
    totals = {}
    for row in readings:
        if row.committed:
            totals[row.proposal] = totals.get(row.proposal, 0.) + row.trust.weight()
    return {t: round(max(-.12, min(.12, value)), 4) for t, value in totals.items()}
