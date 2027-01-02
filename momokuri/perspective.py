"""Approximate other players' public positions, never their hidden cards or orders."""

from dataclasses import dataclass, replace
from functools import lru_cache

from ._exchange import stances
from ._tactics import FoxPlan, fox_plan
from .claims import records
from .events import Ballot, Phase, Speech, View
from .inference import infer
from .roles import Role
from .positions import pledge, positions
from ._model76 import VOTE_ENABLED
from .version import learning, skeptical, coordinated, audited, integrated


@dataclass(frozen=True)
class Observer:
    seat: int
    suspicion: tuple[float, ...]
    trust: tuple[float | None, ...]
    votes: tuple[float, ...]
    village: tuple[float, ...] = ()


@dataclass(frozen=True)
class Perspective:
    observers: tuple[Observer, ...]
    pressure: tuple[float, ...]
    trust: tuple[float | None, ...]
    plan: FoxPlan | None
    public_wolf: tuple[float, ...] = ()

    def observer(self, seat: int) -> Observer:
        for row in self.observers:
            if row.seat == seat:
                return row
        raise ValueError("expected a living seat")

    def summary(self, seat: int) -> dict:
        """Compact JSON for the acting seat's review, including only other living seats."""
        self.observer(seat)
        others = sorted((r for r in self.observers if r.seat != seat),
                        key=lambda r: -r.votes[seat])
        return {
            "pressure": round(self.pressure[seat], 3),
            "trust": _rounded(self.trust[seat]),
            "observers": [{"seat": r.seat, "vote": round(r.votes[seat], 3),
                           "trust": _rounded(r.trust[seat]),
                           "suspicion": round(r.suspicion[seat], 3)} for r in others],
        }


def _rounded(value):
    return None if value is None else round(value, 3)


def perspective(view: View, *, literal=False, learned=None) -> Perspective:
    """Use a pre-reveal snapshot. Strip private fields before even forming the cache key."""
    if not isinstance(view, View) or view.phase is Phase.ENDED:
        raise ValueError("expected a pre-reveal View")
    enabled = (learning.get() and VOTE_ENABLED) if learned is None else learned
    enabled = enabled and not literal and view.phase == Phase.VOTING and view.round == 1
    return _estimate(replace(view, seat=None, known_roles=(), private=(), vote_memory=(), own_vote=None,
                             requested_silence=False, minutes=0), integrated.get(), (audited.get(), coordinated.get(), skeptical.get() and not literal, enabled))


def _tilt(probability, factor):
    """Tilt odds while preserving zero and one."""
    weighted = probability * factor
    return weighted / ((1 - probability) + weighted)


@lru_cache(maxsize=48)
def _estimate(view: View, social: bool, revision: tuple[bool, bool, bool, bool]) -> Perspective:
    # One public inference for the entire board. Do not cache its roster masks.
    belief = infer(view)
    living = sorted(view.alive)
    wolves = {i: belief.probability({i: Role.WOLF}) for i in living}
    foxes = {i: belief.probability({i: Role.FOX}) for i in living}
    village = {i: max(0., 1-belief.hostility(i)-belief.probability({i: Role.BAT})) for i in living}
    calls = positions(view.events, view.day)
    support = belief.credibility()
    baseline = tuple(support.get(i) for i in range(10))
    plan = fox_plan(belief) if view.day >= 3 and view.variant != "B" else None
    ledger = records(view.events)
    reports = {a: {c.target: c.is_wolf for c in claims if c.is_wolf is not None}
               for a, claims in ledger.items()}
    nominations = {i: call.nomination for i, call in calls.items()}
    endorsed, votes = {}, {}
    opinions = stances(view.events, view.day)
    current = False
    for event in view.events:
        if isinstance(event, Ballot) and event.day >= view.day - 1:
            votes = dict(event.votes)
            current = event.day == view.day
        if isinstance(event, Speech) and event.day == view.day:
            if event.trust is not None:
                endorsed[event.actor] = event.trust
            if event.claim and event.claim.retract:
                endorsed = {i: a for i, a in endorsed.items() if a != event.actor}

    def estimate(i):
        targets = view.alive - {i}
        declared, voted = nominations.get(i), votes.get(i)
        favored = endorsed.get(i)
        if opinions.get((i, favored)) == 1:
            favored = None
        own = reports.get(i, {})
        trust = list(baseline)
        trust[i] = None
        suspicion = [0.0] * 10
        village_read = [0.0] * 10
        weights = [0.0] * 10
        # Assumed public positions are weak signals. A voter can be bluffing.
        for j in targets:
            scale = 1.0
            if j in own:
                scale *= 8 if own[j] else 0.1
            if j == declared or (current and j == voted):
                scale *= 2
            elif j == voted:
                scale *= 1.25
            if j == favored:
                scale *= 0.4
            # A tentative opinion shifts this speaker's expected vote only.
            # A concrete proposal, report or open ballot already carries more weight.
            if (not current and j not in (declared, voted, favored) and j not in own
                    and j not in reports.get(favored, {})):
                scale *= 1.5 ** opinions.get((i, j), 0)
            testimony = reports.get(j, {})
            if trust[j] is not None:
                opposed = testimony.get(i) or any(
                    own[k] != testimony[k] for k in own.keys() & testimony.keys()
                )
                trust[j] = _tilt(trust[j], (0.25 if opposed else 1) / scale)
            if j in reports.get(favored, {}):
                scale *= 2 if reports[favored][j] else 0.5
            village_read[j] = _tilt(village[j], 1/scale)
            suspicion[j] = _tilt(wolves[j], scale)
            weights[j] = 0.06 + suspicion[j] + foxes[j]
        total = sum(weights)
        chances = [w / total for w in weights]
        # The latest runoff ballot supersedes a declaration, which in turn
        # supersedes a prior day's vote. Allocate a single vote per observer.
        if current and voted in targets:
            focus, share = voted, 0.65 if view.phase is Phase.VOTING else 0.35
        elif declared in targets:
            focus, share = declared, (0.30 if social and not pledge(calls[i]) else 0.65)
        elif voted in targets:
            focus, share = voted, 0.20
        else:
            focus, share = None, 0
        if revision[2] and not current and declared in targets:
            from .motivation import read
            scenario = read(view.events, view.day, i)
            if scenario and scenario.uncertain:
                # The remaining mass stays with the usual independent choices.
                # If they also argued for a specific alternative, keep that branch.
                lost = share * (1-scenario.reliance)
                share -= lost
                if scenario.alternative in targets:
                    weight = .5*lost / (1-share)
                    chances = [p*(1-weight) for p in chances]
                    chances[scenario.alternative] += weight
        if focus is not None:
            chances = [p * (1 - share) for p in chances]
            chances[focus] += share
        return Observer(i, tuple(suspicion), tuple(trust), tuple(chances), tuple(village_read))

    rows = tuple(estimate(i) for i in living)
    pressure = tuple(sum(row.votes[j] for row in rows) for j in range(10))
    board = Perspective(rows, pressure, baseline, plan, tuple(wolves.get(i,0.) for i in range(10)))
    if revision[3]:
        from .learning import calibrate
        return calibrate(view, board, belief)
    return board
