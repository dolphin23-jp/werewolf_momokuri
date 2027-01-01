"""Evaluate the content of a reply against one listener's independent beliefs."""

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ._constraints import among, counts
from .claims import records
from .events import Ballot, Rebuttal, RebuttalKind as Kind, Speech, View
from .rebuttal import replies, speeches, unbroken
from .roles import Role

if TYPE_CHECKING:
    from .inference import Belief


@dataclass(frozen=True)
class Assessment:
    """Private assessment. Positive points increase suspicion of the respondent."""

    day: int
    actor: int
    reply: Rebuttal
    support: float
    points: float


def _support(view, i, event, reason, prior, trust):
    reply = event.rebuttal
    if reply.kind in (Kind.RETURN, Kind.EARLIER, Kind.OPENING_FOX):
        # The cited vote or dawn corroborates the explanation but does
        # not prove the motivation behind the vote.
        return 1.0
    if reply.kind is Kind.CONTESTED:
        role = records(view.events[:i])[reply.source][0].role
        if reply.source not in trust or not unbroken(view.events[i + 1:], reply.source, role):
            return None
        return 1 - trust[reply.source]
    if reply.source is not None:
        role = Role.MEDIUM if reply.kind is Kind.MEDIUM_REPORT else Role.SEER
        if not unbroken(view.events[i + 1:], reply.source, role):
            return None
        # The listener never uses their own CO (including a bluff) as evidence.
        return trust.get(reply.source)
    if reply.kind is Kind.NON_WOLF:
        p = prior.distribution(reason.target)
        return p[Role.MADMAN] + p[Role.SPY]
    if reply.kind is Kind.LAST_WOLF:
        # Test the danger at the time of the vote, before execution/departures.
        electorate = next(dict(b.votes).keys() for b in view.events[:i]
                          if isinstance(b, Ballot) and b.day == reason.day and b.round == 1)
        idx = prior._index
        return prior._mass(idx.mask(reason.other, Role.WOLF)
                           & counts(idx, electorate, Role.WOLF)[1]
                           & among(idx, electorate, Role.FOX))
    return None  # A denial or desire to break a tie alone changes no odds.


def reassess(view: View, prior: "Belief", *, use_claims: bool, use_votes: bool):
    """All replies share a baseline. Never feed one speaker's conclusion into another."""
    trust = prior.credibility()
    latest = {}
    for i, event in enumerate(view.events):
        if not isinstance(event, Speech) or not event.rebuttal or event.actor == view.seat:
            continue
        reply = event.rebuttal
        # Validate imported observations against the prefix, never against
        # subsequent disclosures or ballots from the rest of the day.
        prefix = replace(view, day=event.day, events=view.events[:i])
        if reply not in replies(prefix, event.actor):
            raise ValueError("rebuttal does not match the public record")
        question = speeches(prefix.events, event.day)[reply.reply_to - 1]
        reason = question.reason
        if not use_votes and (reason or reply.kind is Kind.MEDIUM_REPORT):
            continue
        if not use_claims and (reply.source is not None or reply.kind in (Kind.NON_WOLF, Kind.LAST_WOLF)):
            continue
        support = _support(view, i, event, reason, prior, trust)
        if support is None:
            continue
        # Half the log-weight of an ordinary discrepancy. A weak witness
        # need not be fake. Reserve pushback for very unlikely explanations.
        points = -0.5 if support >= 0.50 else (0.5 if support < 0.10 else 0.0)
        latest[event.actor] = Assessment(event.day, event.actor, reply, support, points)

    factors = []
    for actor, assessment in latest.items():
        if not assessment.points:
            continue
        mask = prior._index.mask(actor, Role.WOLF)
        # A seer's white or a vote against a reported wolf addresses only
        # the wolf hypothesis. It cannot clear a madman, spy or fox.
        if assessment.reply.kind not in (Kind.WHITE_REPORT, Kind.MEDIUM_REPORT):
            for role in (Role.MADMAN, Role.SPY, Role.FOX):
                mask |= prior._index.mask(actor, role)
        factors.append((mask, assessment.points))
    return factors, tuple(latest.values())
