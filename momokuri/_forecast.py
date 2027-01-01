"""Play continuations inside one hypothetical deal, never on the live Game."""

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from random import Random

from ._tactics import MIN_CREDIBILITY, FoxPlan
from .claims import active_claims, black_reports
from .events import Ability, Action, Ballot, Dawn, Phase, Speech, View
from .night import resolve
from .outcome import Preference, evaluate
from .perspective import perspective
from .roles import Role


def _pick(rng: Random, seats: set[int] | frozenset[int]) -> int:
    return rng.choice(sorted(seats))


@dataclass(frozen=True)
class Suspects:
    """Strong hypotheses that only the decision maker can use in later turns."""

    wolves: frozenset[int] = frozenset()
    foxes: frozenset[int] = frozenset()
    plan: FoxPlan | None = None
    staging: frozenset[int] = frozenset()


@dataclass(frozen=True)
class Signals:
    """Public cues only. An accusation is a forecast of pressure, not proof."""

    powers: frozenset[int] = frozenset()
    accused: frozenset[int] = frozenset()
    nominations: tuple[int | None, ...] = (None,) * 10
    credible: frozenset[int] = frozenset()
    plan: FoxPlan | None = None
    credible_black: frozenset[int] = frozenset()
    contenders: frozenset[int] = frozenset()

    @classmethod
    def from_view(cls, view: View) -> "Signals":
        public = replace(view, seat=None, known_roles=(), private=(), vote_memory=(), own_vote=None,
                         requested_silence=False)
        return cls._public(public)

    @classmethod
    @lru_cache(maxsize=32)
    def _public(cls, view: View) -> "Signals":
        claims = active_claims(view.events)
        powers = frozenset(
            i for i, role in claims.items() if role in (Role.SEER, Role.MEDIUM, Role.MAGICIAN)
        )
        votes = [None] * 10
        for event in view.events:
            if isinstance(event, Speech) and event.day == view.day and event.nomination is not None:
                votes[event.actor] = event.nomination
        reports = black_reports(view.events)
        board = perspective(view)
        trusted = frozenset(i for i in claims if (board.trust[i] or 0) >= MIN_CREDIBILITY)
        # Weak or disproved stories still generate discussion. They no
        # longer attract automatic votes or a simulated hunter's protection.
        accused = frozenset(i for i, actors in reports.items() if actors & trusted)
        contenders = frozenset(i for i in view.alive if board.pressure[i] >= 2)
        return cls(powers, frozenset(reports), tuple(votes), trusted, board.plan, accused, contenders)

    @property
    def likely_targets(self) -> frozenset[int]:
        return self.powers & self.credible


class Forecast:
    """A short-lived simulation. Each simulated actor uses its own information.

    Cards determine which actors can act and how actions resolve. For example,
    a simulated wolf can avoid its partner but cannot inspect the hunters' orders.
    """

    def __init__(
        self, view: View, roles: tuple[Role, ...], seed: int,
        suspects: Suspects = Suspects(), signals: Signals = Signals(),
    ) -> None:
        self.suspects = suspects
        self.signals = signals
        self.start_day = view.day
        self.rng = Random(seed)
        self.roles = roles
        self.variant = view.variant
        self.rules = view.rules
        self.seat = view.seat
        self.alive = view.alive
        self.day = view.day
        self.departed = frozenset()
        self.readings = {i: {} for i, role in enumerate(roles) if role is Role.SEER}
        self.known_fox = False
        self.previous = {}
        self.steady = set()
        self.pressure = Counter()
        for event in view.events:
            if isinstance(event, Dawn) and event.day == 2:
                self.known_fox = view.variant != "B" and 0 not in event.missing
            if isinstance(event, Ballot):
                self.pressure = Counter(target for _, target in event.votes)
                if view.round > 1 and event.day == self.day and event.executed is None:
                    votes = dict(event.votes)
                    if self.previous:
                        self.steady &= {i for i, t in votes.items() if self.previous.get(i) == t}
                    else:
                        self.steady = set(votes)
                    self.previous = votes
        for action in view.private:
            if isinstance(action, Action) and action.ability is Ability.DIVINE:
                self.readings[self.seat][action.target] = action.is_wolf

    def _vote(self, voter: int, wolves: set[int], front: set[int]) -> int:
        role = self.roles[voter]
        choices = self.alive - {voter}
        stated = self.signals.nominations[voter] if self.day == self.start_day else None
        if role in (Role.WOLF, Role.SPY):
            if (role is Role.WOLF and len(self.alive) > 2 * len(wolves) + 1
                    and stated in wolves and stated in choices
                    and voter not in self.suspects.staging):
                # A wolf who publicly named a partner may follow through.
                if self.rng.random() < 0.75:
                    return stated
            choices -= wolves
        if self.known_fox and 0 in choices and role not in (Role.BAT, Role.FOX):
            return 0
        if role is Role.SLAVE:
            noble = self.roles.index(Role.NOBLE)
            if noble in choices:
                return noble
        if self.day == self.start_day and role not in (Role.FOX, Role.BAT):
            plan = self.suspects.plan if voter == self.seat else self.signals.plan
            if plan and plan.target in choices:
                choices -= {plan.hold}
                if self.rng.random() < 0.75:
                    return plan.target
        if voter == self.seat:
            # Preserve this seat's prior information across simulated turns.
            # A later reading takes precedence over an earlier suspicion.
            seen = self.readings.get(voter, {})
            foxes = (choices & self.suspects.foxes) - seen.keys()
            if foxes and role not in (Role.FOX, Role.BAT):
                return _pick(self.rng, foxes)
            suspects = (choices & self.suspects.wolves) - seen.keys()
            if suspects and role not in (Role.WOLF, Role.SPY, Role.MADMAN):
                return _pick(self.rng, suspects)
        if role is Role.SEER:
            reads = self.readings[voter]
            black = {i for i in choices if reads.get(i)}
            if black:
                return _pick(self.rng, black)
            choices = choices - reads.keys() or choices
        if stated in choices and self.rng.random() < 0.75:
            return stated
        accused = self.signals.credible_black & choices
        if accused and self.rng.random() < 0.55:
            return _pick(self.rng, accused)
        # An exposed player may switch to a viable rival. Only the publicly
        # estimated field matters here, never another player's pending ballot.
        if self.day == self.start_day and voter in self.signals.contenders and not front:
            rivals = self.signals.contenders & choices
            if rivals and self.rng.random() < 0.55:
                return _pick(self.rng, rivals)
        # Favour likely contenders without assuming the private votes are known.
        if front & choices and self.rng.random() < 0.65:
            return _pick(self.rng, front & choices)
        return _pick(self.rng, choices)

    def ballot(self, round_no: int, choice: int | None) -> Preference | None:
        """Predict all voters, including possible changes of vote after a tie."""
        wolves = {i for i in self.alive if self.roles[i] is Role.WOLF}
        for _ in range(round_no, 5):
            front = set()
            if self.previous:
                tally = Counter(self.previous.values())
                high = max(tally.values())
                front = {i for i, n in tally.items() if n == high and i in self.alive}
            elif self.pressure:
                front = {i for i in self.alive if self.pressure[i] >= 2}
            votes = {}
            for voter in sorted(self.alive):
                if choice is not None and voter == self.seat:
                    votes[voter] = choice
                elif (voter in self.previous and self.previous[voter] in front
                      and ((round_no == 4 and voter in self.steady) or self.rng.random() < 0.60)):
                    votes[voter] = self.previous[voter]
                else:
                    votes[voter] = self._vote(voter, wolves, front)
            self.pressure = Counter(votes.values())
            top = self.pressure.most_common(2)
            if len(top) == 1 or top[0][1] > top[1][1]:
                self.alive -= {top[0][0]}
                self.previous = {}
                return None
            self.previous = votes
            choice = None  # The next round will allow a new decision.
        return Preference.DRAW

    def night(self, actor: int | None, choice: int | None) -> None:
        self.previous.clear()
        self.steady.clear()
        rng = self.rng
        wolves = {i for i in self.alive if self.roles[i] is Role.WOLF}
        if self.day == 1:
            attack = 0
        elif actor in wolves:
            attack = choice
        else:
            targets = self.alive - wolves
            if self.known_fox:
                targets -= {0}
            if self.seat in wolves:
                targets = targets - self.suspects.foxes or targets
            claimed = targets & self.signals.likely_targets
            if claimed and rng.random() < 0.6:
                targets = claimed
            # A player with few votes is harder to remove during the day.
            a, b = _pick(rng, targets), _pick(rng, targets)
            attack = a if self.pressure[a] <= self.pressure[b] else b

        guards, divinations = {}, {}
        depart, revive = False, None
        for seat in sorted(self.alive):
            role = self.roles[seat]
            if role is Role.SEER:
                others = self.alive - {seat}
                unexamined = others - self.readings[seat].keys()
                if seat == actor:
                    divinations[seat] = choice
                elif self.known_fox and 0 in others:
                    divinations[seat] = 0
                elif seat == self.seat and unexamined & self.suspects.foxes:
                    divinations[seat] = _pick(rng, unexamined & self.suspects.foxes)
                else:
                    divinations[seat] = _pick(rng, unexamined or others)
            elif role is Role.HUNTER and self.day >= 2:
                others = self.alive - {seat}
                if self.known_fox:
                    others -= {0}
                if seat == self.seat:
                    safe = others - self.suspects.wolves - self.suspects.foxes
                    others = safe or others
                claimed = others & self.signals.likely_targets
                if seat != actor and claimed and rng.random() < 0.6:
                    others = claimed
                guards[seat] = choice if seat == actor else _pick(rng, others)
            elif role is Role.MAGICIAN and self.day >= 3:
                dead = frozenset(range(10)) - self.alive
                if actor == seat:
                    revive = choice
                elif dead:
                    revive = 0 if 0 in dead and rng.random() < 0.55 else _pick(rng, dead)
            elif role is Role.SPY and self.day >= 2:
                # A spy knows the wolves, but not their intended attack.
                if actor == seat:
                    depart = choice is not None
                else:
                    urgent = len(self.alive) <= 2 * len(wolves) + 2
                    fox = self.known_fox and 0 in self.alive
                    if seat == self.seat and self.suspects.foxes & self.alive:
                        fox = True
                    depart = not fox and (urgent or rng.random() < 0.35)

        report = resolve(
            self.roles, self.alive, self.day, self.rules, rng, attack=attack,
            divinations=divinations, guards=guards, revive=revive, depart=depart,
        )
        # Match the single probability draw consumed by resolve on a revival
        # attempt. Skipping and failing then lead to identical future randomness.
        if revive is None and self.variant == "C" and self.day >= 3:
            rng.random()
        for seer, target in report.divinations:
            self.readings[seer][target] = target in wolves
        missing = {i for i, _ in report.deaths}
        if report.departed is not None:
            self.departed |= {report.departed}
            missing.add(report.departed)
        if self.day == 1:
            self.known_fox = self.variant != "B" and 0 not in missing
        self.alive -= missing
        if report.revived is not None:
            self.alive |= {report.revived}
        self.day += 1

    def play(self, view: View, choice: int | None) -> Preference | None:
        """Use the proposed action exactly once. None denotes horizon exhaustion."""
        night = view.phase is Phase.NIGHT
        # Revivals can extend special C indefinitely. A cutoff is not a draw.
        for step in range(40):
            if night:
                self.night(self.seat if step == 0 else None, choice)
            else:
                tie = self.ballot(view.round if step == 0 else 1, choice if step == 0 else None)
                if tie is Preference.DRAW:
                    return tie
            result = evaluate(self.roles, self.alive, self.departed)
            if result is not None:
                return result.preferences[self.seat]
            night = not night
        return None
