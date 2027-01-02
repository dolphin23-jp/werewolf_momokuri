"""Read already-open ballots in their original public context."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import lru_cache

from ._constraints import among
from ._rosters import RosterIndex
from .claims import records
from .events import Ballot, ReasonKind, Speech, VoteReason
from .roles import Role
from .positions import indirect, positions
from .version import deliberating, coordinated, audited


def _leaders(tally: Counter) -> set[int]:
    high = max(tally.values())
    return {i for i in tally if tally[i] == high}


def _instead(ballot: Ballot, target: int, other: int) -> set[int]:
    """Who would lead if one vote went to other instead of target?"""
    tally = Counter(t for _, t in ballot.votes)
    tally[target] -= 1
    tally[other] += 1
    return _leaders(tally)


def _readings(history) -> dict[int, bool]:
    readings = {}
    for claim in history:
        if claim.role is Role.SEER and claim.target is not None:
            if claim.target in readings and readings[claim.target] != claim.is_wolf:
                # No unambiguous public verdict on this target.
                readings[claim.target] = None
            else:
                readings[claim.target] = claim.is_wolf
    return {i: black for i, black in readings.items() if black is not None}


def _history(events: Iterable[object], use_claims: bool) -> tuple[Speech | Ballot, ...]:
    # Only the prefix through the latest reveal matters. New statements
    # cannot be used to reinterpret the words preceding a past ballot.
    history = []
    if coordinated.get():
        events = tuple(events)
        active = set()
        for index, event in enumerate(events):
            if isinstance(event, Ballot) and event.round == 1:
                active.update(positions(events[:index], event.day).values())
    end = 0
    for event in events:
        if isinstance(event, Ballot):
            history.append(event)
            end = len(history)
        elif isinstance(event, Speech) and (
            (event.nomination is not None and not (audited.get() and indirect(event))
             and (not coordinated.get() or event in active))
            or (use_claims and event.claim is not None)
        ):
            history.append(event)
    return tuple(history[:end])


@lru_cache(maxsize=64)
def _reasons(history: tuple[Speech | Ballot, ...]) -> tuple[VoteReason, ...]:
    result = []
    proposals = {}
    previous = None
    for index, event in enumerate(history):
        if isinstance(event, Speech):
            if event.nomination is not None:
                proposals[event.day, event.actor] = event.nomination
            continue
        if event.round == 1:
            ledger = records(history[:index])
            for actor, target in event.votes:
                verdicts = _readings(ledger.get(actor, ()))
                proposed = proposals.get((event.day, actor))
                if verdicts.get(target) is False:
                    result.append(VoteReason(ReasonKind.WHITE_VOTE, event.day, 1, actor, target))
                elif proposed is not None and proposed != target:
                    kind = ReasonKind.BLACK_DODGE if verdicts.get(proposed) else ReasonKind.MISMATCH
                    result.append(VoteReason(kind, event.day, 1, actor, target, proposed))
        elif (previous and previous.day == event.day and previous.round + 1 == event.round
              and previous.executed is None and event.executed is not None):
            old_votes = dict(previous.votes)
            tied = _leaders(Counter(old_votes.values()))
            for actor, target in event.votes:
                old = old_votes.get(actor)
                if (actor in tied or old == target or old not in tied or target not in tied
                        or target != event.executed):
                    continue
                # Do not infer protection from an arbitrary change of mind.
                if old in _instead(event, target, old):
                    result.append(VoteReason(ReasonKind.RESCUE, event.day, event.round,
                                             actor, target, old))
        previous = event
    return tuple(result)


def vote_reasons(events: Iterable[object], *, use_claims: bool = True) -> tuple[VoteReason, ...]:
    """Return at most one citable discrepancy per voter per revealed round."""
    return _reasons(_history(events, use_claims))


def pivotal(reason: VoteReason, events: Iterable[object]) -> bool:
    """Would the proposed target alone have been executed with this one vote?"""
    if reason.other is None:
        return False
    for event in events:
        if isinstance(event, Ballot) and (event.day, event.round) == (reason.day, reason.round):
            return (event.executed != reason.other
                    and _instead(event, reason.target, reason.other) == {reason.other})
    return False


def intervention(reason, events):
    """A new active report between the declaration and ballot may justify changing.
    Order of public events cannot establish when a sealed early vote was cast.
    """
    if reason.kind != ReasonKind.MISMATCH:
        return None
    prefix = []
    for e in events:
        if isinstance(e, Ballot) and e.day == reason.day:
            break
        prefix.append(e)
    call = positions(prefix, reason.day).get(reason.actor)
    if not call or call.nomination != reason.other:
        return None
    index = max(i for i,e in enumerate(prefix) if e == call)
    active = records(prefix)
    before = records(prefix[:index])
    for e in prefix[index+1:]:
        if not isinstance(e, Speech) or e.actor == reason.actor or not e.claim:
            continue
        c = e.claim
        if (c.role != Role.SEER or c not in active.get(e.actor, ())
                or c in before.get(e.actor, ())):
            continue
        if ((c.target == reason.target and c.is_wolf is True)
                or (c.target == reason.other and c.is_wolf is False)):
            return f"席{e.actor}が席{c.target}に" + ("●" if c.is_wolf else "○")
    return None


def describe(reason: VoteReason, events: Iterable[object]) -> str:
    """Describe the evidence and mark suspicions as questions or hypotheses."""
    actor, target, other = reason.actor, reason.target, reason.other
    when = f"{reason.day}日目"
    if reason.kind is ReasonKind.WHITE_VOTE:
        return (f"{when}の初回、席{actor}は自分が○を出した席{target}に投票してる。"
                f"席{actor}の占いは騙りかもしれない。")
    if reason.kind is ReasonKind.RESCUE:
        return (f"{when}の第{reason.round}回、席{actor}は同票の席{other}から席{target}に票替え。"
                f"席{other}をかばったのかな。席{actor}が気になる。")
    claim = "自分が●を出した" if reason.kind is ReasonKind.BLACK_DODGE else ""
    fact = f"{when}、席{actor}は{claim}席{other}を推したのに、初回は席{target}に投票。"
    if deliberating.get() and (update := intervention(reason, events)):
        return fact + f"提案後に{update}を出したね。判断を変えたのはそのため？"
    if pivotal(reason, events):
        timing = "初回で" if any(isinstance(e, Ballot) and e.day == reason.day
                                 and e.round > 1 for e in events) else ""
        return fact + f"提案どおりなら{timing}席{other}が吊れていたよ。席{actor}を疑ってる。"
    return fact + f"席{actor}が気になる。投票先が違ったのはどうして？"


def vote_factors(
    idx: RosterIndex, events: tuple, observer: int | None, use_claims: bool,
) -> tuple[list[tuple[int, int]], tuple[VoteReason, ...]]:
    """One bounded behavioral adjustment per actor, one per unordered wolf pair."""
    history = _history(events, use_claims)
    reasons = tuple(r for r in _reasons(history) if r.actor != observer)
    factors = []
    # A real vote against a seat, especially a decisive one, is evidence
    # against the two wolves being that pair. Sacrifices remain possible.
    against = {}
    targets = defaultdict(set)
    for ballot in history:
        if not isinstance(ballot, Ballot):
            continue
        tally = Counter(t for _, t in ballot.votes)
        for actor, target in ballot.votes:
            if actor == observer:
                continue
            targets[actor].add(target)
            level = 1
            if target == ballot.executed:
                margin = tally[target] - max((n for i, n in tally.items() if i != target), default=0)
                level = 3 if margin == 1 else 2
            pair = tuple(sorted((actor, target)))
            against[pair] = max(against.get(pair, 0), level)
    # There are only two wolves. Pair masks are disjoint, so all pairs of
    # equal strength can share a single weight without counting echoes.
    masks = Counter()
    for (a, b), level in against.items():
        masks[level] |= idx.mask(a, Role.WOLF) & idx.mask(b, Role.WOLF)
    factors.extend((mask, -level) for level, mask in masks.items() if mask)

    # In the spy variant, only the spy knows the wolves. A vote against
    # one is weak evidence against that *directed* combination, once only.
    if idx.spy:
        opposed = 0
        for actor, recipients in targets.items():
            opposed |= idx.mask(actor, Role.SPY) & among(idx, recipients, Role.WOLF)
        factors.append((opposed, -1))

    unexplained = [r for r in reasons if not (
        deliberating.get() and use_claims and intervention(r, events))]
    mismatches = Counter(r.actor for r in unexplained if r.kind is ReasonKind.MISMATCH)
    strongest = {}
    for reason in unexplained:
        actor = reason.actor
        # A runoff switch can be a normal attempt to break a tie. It is
        # worth asking about, but cannot by itself show a secret alliance.
        if reason.kind is ReasonKind.RESCUE:
            continue
        # A nomination is not a promise. An isolated discrepancy warrants a
        # question, but only repeated or pivotal ones increase suspicion.
        if (reason.kind is ReasonKind.MISMATCH and mismatches[actor] < 2
                and not pivotal(reason, history)):
            continue
        level = 1 if reason.kind is ReasonKind.MISMATCH else 2
        strongest[actor] = max(strongest.get(actor, 0), level)
    for actor, level in strongest.items():
        bluff = (idx.mask(actor, Role.WOLF) | idx.mask(actor, Role.MADMAN)
                 | idx.mask(actor, Role.SPY))
        if level == 2:
            bluff |= idx.mask(actor, Role.FOX)
            factors.append((idx.mask(actor, Role.SEER), -1))
        factors.append((bluff, 1))
    return factors, reasons
