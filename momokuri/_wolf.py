"""A wolf's public commitments and the risk of exposing a partner."""

from random import Random

from ._plan import Plan, Tactic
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


def _pressure(view, partner):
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
    return opponents, accusers


def _at_risk(opponents, accusers):
    voices = len(opponents | accusers)
    return voices >= 3 or (bool(accusers) and voices >= 2)


def _can_lose_partner(view):
    return len(view.alive) > 5 and (
        view.variant == "B" or infer(view).living_counts(Role.FOX).get(1, 0) < 0.5
    )


def partner_reading(view: View, rng: Random) -> tuple[int, bool] | None:
    """Suggest white, black, or no reading on a living partner, pending a cover check."""
    partner = _partner(view)
    if partner is None:
        return None
    opponents, accusers = _pressure(view, partner)

    # A partner already in danger can lend credibility to the surviving wolf.
    # Keep both votes close to parity, or while the fox probably survives.
    if _at_risk(opponents, accusers):
        return (partner, True) if _can_lose_partner(view) else None

    # Challenge a lone black result or cover a partner gathering votes.
    if accusers or len(opponents) >= 2 or rng.random() < (0.6 if opponents else 0.2):
        return partner, False
    return None


def partner_plan(view: View, eligible: frozenset[int]) -> Plan | None:
    """Redirect pressure or publicly cut ties, without disclosing team knowledge."""
    partner = _partner(view)
    if partner is None:
        return None
    own = records(view.events).get(view.seat, ())
    if accused_partner(view) is not None:
        return Plan(partner, f"私の●の席{partner}を吊りたい。", tactic=Tactic.BUS, focus=partner)
    opponents, accusers = _pressure(view, partner)
    cleared = any(c.role is Role.SEER and c.target == partner and c.is_wolf is False for c in own)
    if (not cleared and _at_risk(opponents, accusers) and _can_lose_partner(view)
            and not any(c.target in view.alive and c.is_wolf for c in own)):
        if accusers:
            line = (f"席{min(accusers)}の●だけなら迷うけど、ほかにも席{partner}を疑う人がいる。"
                    f"私も席{partner}を吊りたい。")
        else:
            line = (f"前の投票と今日の提案で、席{partner}を挙げた人が{len(opponents)}人いる。"
                    f"私も席{partner}に入れるよ。")
        return Plan(partner, line, tactic=Tactic.BUS, focus=partner)
    today = {e.actor: e.nomination for e in view.events if isinstance(e, Speech)
             and e.day == view.day and e.nomination is not None}
    fresh = {i for i in opponents if today.get(i) == partner}
    attackers = (accusers | fresh | (opponents if len(opponents) >= 2 else set())) & eligible
    if not attackers:
        return None
    target = max(sorted(attackers), key=lambda i: (i in accusers, i in fresh))
    if target in accusers:
        opening = f"私が占った席{partner}は○だよ。" if cleared else f"席{partner}への●はまだ信じきれない。"
        line = opening + f"むしろ●を出した席{target}が騙りに見える。今日は席{target}を吊りたい。"
    else:
        action = f"今日、席{partner}を推した" if target in fresh else f"昨日、席{partner}に投票した"
        line = (f"{action}席{target}の方が気になる。"
                f"席{partner}に疑いを集めたいように見えるんだ。")
    return Plan(target, line, tactic=Tactic.DEFEND, focus=partner)
