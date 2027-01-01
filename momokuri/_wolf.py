"""A wolf's public commitments and the risk of exposing a partner."""

from random import Random

from .claims import black_reports, records
from .events import Ballot, Phase, Speech, View
from .inference import infer
from .roles import Role


def _partner(view: View) -> int | None:
    if (view.phase is Phase.ENDED or view.seat not in view.alive
            or dict(view.known_roles).get(view.seat) is not Role.WOLF):
        return None
    return next((i for i, role in view.known_roles
                 if role is Role.WOLF and i != view.seat and i in view.alive), None)


def accused_partner(view: View) -> int | None:
    """Living partner still named black in this wolf's active seer story."""
    partner = _partner(view)
    if partner is not None:
        for claim in reversed(records(view.events).get(view.seat, ())):
            if claim.role is Role.SEER and claim.target == partner:
                return partner if claim.is_wolf else None
    return None


def partner_reading(view: View, rng: Random) -> tuple[int, bool] | None:
    """Suggest white, black, or no reading on a living partner, pending a cover check."""
    partner = _partner(view)
    if partner is None:
        return None

    # Each voter has one voice. Today's public suggestion supersedes yesterday's
    # final vote. Repeating one's own accusation adds no further pressure.
    audience = view.alive - {view.seat, partner}
    votes = {}
    for event in view.events:
        if isinstance(event, Ballot) and event.day == view.day - 1:
            votes = dict(event.votes)
        elif isinstance(event, Speech) and event.day == view.day and event.nomination is not None:
            votes[event.actor] = event.nomination
    opponents = {i for i in audience if votes.get(i) == partner}
    accusers = black_reports(view.events).get(partner, set()) & audience
    voices = len(opponents | accusers)

    # A partner already in danger can lend credibility to the surviving wolf.
    # Keep both votes close to parity, or while the fox probably survives.
    if voices >= 3 or (accusers and voices >= 2):
        if len(view.alive) <= 5:
            return None
        if view.variant != "B" and infer(view).living_counts(Role.FOX).get(1, 0) >= 0.5:
            return None
        return partner, True

    # Challenge a lone black result or cover a partner gathering votes.
    if accusers or voices >= 2 or rng.random() < (0.6 if voices else 0.2):
        return partner, False
    return None
