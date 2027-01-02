"""Play continuations inside one hypothetical deal, never on the live Game."""

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from random import Random

from ._tactics import MIN_CREDIBILITY, FoxPlan
from .claims import active_claims, black_reports
from .events import Ability, Action, Ballot, Dawn, Phase, View
from .night import resolve
from .outcome import Preference, evaluate
from .perspective import perspective
from .roles import Role
from .version import learning, skeptical, coordinated, audited, advanced, integrated
from .ballot import declarations, firm
from ._council import Council, council
from .discovery import TOWN
from .positions import ledger
from .events import DialogueKind as K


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
    seers: frozenset[int] = frozenset()
    promises: frozenset[int] = frozenset()
    tentative: frozenset[int] = frozenset()
    joint: Council | None = None
    orders: tuple[tuple[int, Role, int], ...] = ()

    reliance: tuple[float, ...] = (1.,) * 10
    alternatives: tuple[int | None, ...] = (None,) * 10

    @classmethod
    def from_view(cls, view: View) -> "Signals":
        public = replace(view, seat=None, known_roles=(), private=(), vote_memory=(), own_vote=None,
                         requested_silence=False)
        base = cls._public(public, integrated.get(), (audited.get(), coordinated.get(), skeptical.get(), learning.get()))
        if not coordinated.get():
            return base
        # council() has its own cache keyed by policy, research mode and local history.
        joint = council(public)
        book = ledger(public.events, public.day)
        orders = tuple((actor, role, target)
                       for kind, role in ((K.GUARD, Role.HUNTER), (K.DIVINE, Role.SEER),
                                          (K.REVIVE, Role.MAGICIAN))
                       for actor, target in book.orders(kind, public.alive).items())
        return replace(base, joint=joint, orders=orders) if joint or orders else base

    @classmethod
    @lru_cache(maxsize=32)
    def _public(cls, view: View, social: bool, revision: tuple[bool, bool, bool, bool]) -> "Signals":
        claims = active_claims(view.events)
        powers = frozenset(
            i for i, role in claims.items() if role in (Role.SEER, Role.MEDIUM, Role.MAGICIAN)
        )
        votes = [None] * 10
        calls = declarations(view)
        for actor, call in calls.items():
            votes[actor] = call.nomination
        reports = black_reports(view.events)
        board = perspective(view)
        trusted = frozenset(i for i in claims if (board.trust[i] or 0) >= MIN_CREDIBILITY)
        # Weak or disproved stories still generate discussion. They no
        # longer attract automatic votes or a simulated hunter's protection.
        accused = frozenset(i for i, actors in reports.items() if actors & trusted)
        contenders = frozenset(i for i in view.alive if board.pressure[i] >= 2)
        seers = frozenset(i for i, r in claims.items() if r is Role.SEER)
        promises = frozenset(i for i, e in calls.items() if firm(e))
        factors = [1.] * 10
        alternatives = [None] * 10
        if revision[2] and view.round == 1:
            from .motivation import read
            for actor in promises:
                if scenario := read(view.events, view.day, actor):
                    factors[actor] = scenario.reliance
                    alternatives[actor] = scenario.alternative
        return cls(powers, frozenset(reports), tuple(votes), trusted, board.plan, accused,
                   contenders, seers, promises,
                   frozenset(calls) - promises if social else frozenset(),
                   reliance=tuple(factors), alternatives=tuple(alternatives))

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
        self.reply = None
        self.scenario_seed = seed
        self.suspects = suspects
        self.signals = signals
        self.advanced = advanced.get()
        self.claimants = set(signals.seers)
        self.new_black = set()
        self.last_guard = {}
        self.start_day = view.day
        self.participant = view.participant
        self.initial_phase = view.phase
        self.executed = None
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
            if (self.advanced and isinstance(action, Action) and action.ability is Ability.GUARD
                    and action.night == self.day - 1 and any(
                        isinstance(e, Dawn) and e.day == self.day and not e.missing for e in view.events)):
                self.last_guard[self.seat] = action.target
            if isinstance(action, Action) and action.ability is Ability.DIVINE:
                self.readings[self.seat][action.target] = action.is_wolf

    def _vote(self, voter: int, wolves: set[int], front: set[int]) -> int:
        role = self.roles[voter]
        choices = self.alive - {voter}
        stated = self.signals.nominations[voter] if self.day == self.start_day else None
        reliability = self.signals.reliance[voter] if voter != self.seat else 1.
        if role in (Role.WOLF, Role.SPY):
            if (role is Role.WOLF and len(self.alive) > 2 * len(wolves) + 1
                    and stated in wolves and stated in choices
                    and voter not in self.suspects.staging):
                # A wolf who publicly named a partner may follow through.
                if self.rng.random() < 0.75 * reliability:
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
        if self.advanced and self.new_black and role not in (Role.WOLF, Role.MADMAN, Role.SPY):
            suspects = choices & self.new_black
            if suspects and self.rng.random() < .62:
                return _pick(self.rng, suspects)
        follow = .75
        if self.advanced:
            follow = .78 if voter in self.signals.promises else .52
            if voter in self.signals.tentative:
                follow = .30
        if stated in choices:
            draw = self.rng.random()
            if draw < follow * reliability:
                return stated
            alternative = self.signals.alternatives[voter]
            if alternative in choices and draw < follow * (1+reliability)/2:
                return alternative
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
        for current_round in range(round_no, 5):
            front = set()
            if self.previous:
                tally = Counter(self.previous.values())
                high = max(tally.values())
                front = {i for i, n in tally.items() if n == high and i in self.alive}
            elif self.pressure:
                front = {i for i in self.alive if self.pressure[i] >= 2}
            votes = {}
            for voter in sorted(self.alive):
                # Use only the sampled voter's own role and the public agreement.
                # A human participant is not controlled by the automated policy.
                joint = self.signals.joint
                agreed = None
                if (joint and self.day == self.start_day and voter != self.participant
                        and self.roles[voter] in TOWN):
                    agreed = joint.ballot_target(voter, self.alive, current_round)
                if choice is not None and voter == self.seat:
                    votes[voter] = choice
                elif agreed is not None:
                    votes[voter] = agreed
                elif (voter in self.previous and self.previous[voter] in front
                      and ((round_no == 4 and voter in self.steady) or self.rng.random() < 0.60)):
                    votes[voter] = self.previous[voter]
                else:
                    votes[voter] = self._vote(voter, wolves, front)
            self.pressure = Counter(votes.values())
            top = self.pressure.most_common(2)
            if len(top) == 1 or top[0][1] > top[1][1]:
                self.executed = top[0][0]
                self.alive -= {self.executed}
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
            if self.advanced:
                claimed |= targets & self.claimants
            if claimed and rng.random() < 0.6:
                targets = claimed
            # A player with few votes is harder to remove during the day.
            a, b = _pick(rng, targets), _pick(rng, targets)
            attack = a if self.pressure[a] <= self.pressure[b] else b
            if self.reply and self.reply.deny and self.day == self.start_day:
                eligible = self.alive - wolves
                if self.known_fox:
                    eligible -= {0}
                victim = self.reply.raid(self.executed, eligible, Random(self.scenario_seed ^ 0xDA7A))
                if victim is not None:
                    attack = victim

        guards, divinations, redirects = {}, {}, {}
        depart, revive = False, None
        for seat in sorted(self.alive):
            role = self.roles[seat]
            if (seat not in (actor, self.participant) and self.day == self.start_day
                    and self.day >= 2 and role in (Role.HUNTER, Role.SEER, Role.MAGICIAN)):
                joint = self.signals.joint
                allowed = None
                if joint and (self.initial_phase is Phase.NIGHT or self.executed == joint.target):
                    allowed = joint.night_targets(role, seat, self.alive - {seat})
                if not allowed:
                    for who, ability_role, target in self.signals.orders:
                        if (who == seat and ability_role is role and seat != target
                                and (target in self.alive) != (role is Role.MAGICIAN)):
                            allowed = {target}
                            break
                if allowed:
                    t = next(iter(allowed)) if len(allowed) == 1 else _pick(rng, allowed)
                    if role is Role.HUNTER:
                        guards[seat] = t
                    elif role is Role.SEER:
                        divinations[seat] = t
                    else:
                        revive = t
                    continue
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
                if (self.reply and self.reply.counter and self.day == self.start_day
                        and actor in wolves and (cover := others.intersection(self.reply.watched))):
                    # Public case only. The hunter cannot see the chosen attack.
                    # Still consume the baseline guard draws so other actors
                    # get the same random stream in both continuations.
                    redirects[seat] = _pick(Random(self.scenario_seed + seat), cover)
                if self.advanced and seat != actor:
                    prior = self.last_guard.get(seat)
                    if prior in others and rng.random() < .68:
                        guards[seat] = prior
                        continue
                    seers = self.claimants & others
                    if seers and rng.random() < .55:
                        guards[seat] = _pick(rng, seers)
                        continue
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
                    wait = self.advanced and self.day == 2 and not urgent
                    depart = not wait and not fox and (urgent or rng.random() < 0.35)

        guards.update(redirects)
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
        if self.advanced:
            self.last_guard = {} if missing else dict(report.guards)
            self._disclose(report.divinations)
            if self.reply and self.day == self.start_day and self.executed is not None:
                self.new_black.update(self.reply.disputed(self.executed, self.alive, self.roles, rng))
        self.day += 1

    def _disclose(self, readings):
        """One compressed reporting round. Only speakers alive at dawn can
        add public pressure. Actual reports and simulated lies look alike."""
        self.new_black.clear()
        for speaker, target in readings:
            if speaker not in self.alive:
                continue
            black = self.readings[speaker][target]
            if black or self.variant != "B" or self.day >= 2:
                self.claimants.add(speaker)
                if black and target in self.alive:
                    self.new_black.add(target)
        for speaker in sorted(self.claimants & self.alive):
            role = self.roles[speaker]
            if role not in (Role.WOLF, Role.MADMAN, Role.FOX, Role.SPY):
                continue
            options = self.alive - {speaker}
            if role in (Role.WOLF, Role.SPY):
                options = {i for i in options if self.roles[i] is not Role.WOLF}
            if options and self.rng.random() < .35:
                self.new_black.add(_pick(self.rng, options))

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
