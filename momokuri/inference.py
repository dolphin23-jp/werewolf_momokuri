"""Seat-local role inference. The only input from a match is an immutable View."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from itertools import combinations
from math import fsum, log2
from random import Random

from ._constraints import among, counts, night_mask, status_mask
from ._reassessment import Assessment, reassess
from ._rosters import RosterIndex, index
from ._testimony import testimony
from .events import Ability, Action, Ballot, Dawn, Speech, View, VoteReason, Whisper
from .intents import IntentRead, read_intents
from .lines import LineRead, read_lines
from .roles import Role
from .votes import vote_factors


class Contradiction(ValueError):
    """The observations cannot be explained by any legal assignment."""


@dataclass(frozen=True)
class Deduction:
    reason: str
    before: int
    after: int


@dataclass(frozen=True)
class Evidence:
    """A soft, explicitly supplied hypothesis. Each point doubles its relative weight."""

    source: str
    assignment: Mapping[int, Role]
    points: int


def _matches(idx: RosterIndex, assignment: Mapping[int, Role]) -> int:
    bits = idx.all
    for seat, role in assignment.items():
        bits &= idx.mask(seat, role)
    return bits


def _select(bits: int, rank: int) -> int:
    """Index of a ranked set bit, without creating a list of up to 725,760 indices."""
    offset = 0
    while bits.bit_length() > 1:
        half = bits.bit_length() // 2
        lower = bits & ((1 << half) - 1)
        count = lower.bit_count()
        if rank < count:
            bits = lower
        else:
            rank -= count
            offset += half
            bits >>= half
    return offset


@dataclass(frozen=True)
class ExecutionRisk:
    """Posterior risk of an immediate fox victory if this seat is executed."""

    last_wolf: float
    parity: float

    @property
    def fox_win(self) -> float:
        return min(1.0, self.last_wolf + self.parity)


@dataclass(frozen=True)
class Belief:
    """Feasibility is independent of prior probabilities and soft evidence."""

    count: int
    deductions: tuple[Deduction, ...]
    alive: frozenset[int]
    _index: RosterIndex = field(repr=False)
    _possible: int = field(repr=False)
    _groups: tuple[tuple[int, float], ...] = field(repr=False)
    _support: tuple[tuple[int, int], ...] = field(repr=False)
    vote_reasons: tuple[VoteReason, ...] = ()
    assessments: tuple[Assessment, ...] = ()
    intents: tuple[IntentRead, ...] = ()
    lines: tuple[LineRead, ...] = ()

    def wolf_pairs(self) -> dict[tuple[int, int], float]:
        """Joint distribution over original wolf pairs. Death never changes a card."""
        pairs = {}
        for a, b in combinations(range(1, 10), 2):
            mass = self.probability({a: Role.WOLF, b: Role.WOLF})
            if mass:
                pairs[a, b] = mass
        return pairs

    def wolf_partners(self, seat: int) -> dict[int, float]:
        """P(other wolf | seat is a wolf), including dead seats. Empty if impossible."""
        given = self.probability({seat: Role.WOLF})
        if not given:
            return {}
        partners = {}
        for (a, b), mass in self.wolf_pairs().items():
            if seat in (a, b):
                partners[b if seat == a else a] = mass / given
        return partners

    def credibility(self) -> dict[int, float]:
        """Mass compatible with each other speaker's card and entire active story."""
        return {actor: self._mass(mask) for actor, mask in self._support}

    def assuming_story(self, actor: int):
        """A conditional branch only. Never turn an endorsement into a hard fact."""
        mask = self._possible & dict(self._support).get(actor, 0)
        mass = self._mass(mask)
        if not mass:
            return None
        groups = tuple((bits & mask, weight / mass) for bits, weight in self._groups if bits & mask)
        assumption = Deduction(f"assume seat {actor}'s active reports", self.count, mask.bit_count())
        return replace(self, count=mask.bit_count(), deductions=self.deductions+(assumption,),
                       _possible=mask, _groups=groups)

    def story_possible(self, actor: int) -> bool:
        """Hard feasibility of the full active report, independent of its soft weight."""
        return bool(self._possible & dict(self._support).get(actor, 0))

    def story_and_wolf(self, actor: int, target: int) -> float:
        return self._mass(dict(self._support).get(actor, 0) & self._index.mask(target, Role.WOLF))

    @cached_property
    def horizon(self):
        from .continuation import Horizon
        return Horizon(self)

    def execution_risks(self) -> dict[int, ExecutionRisk]:
        """Evaluate each hypothetical execution on the same weighted rosters.

        Only a living fox can win. It wins when the last wolf dies or when
        removing a human leaves an equal number of wolves and humans.
        """
        idx = self._index
        fox = among(idx, self.alive, Role.FOX) & self._possible
        if not fox:
            return dict.fromkeys(self.alive, ExecutionRisk(0.0, 0.0))
        wolves = counts(idx, self.alive, Role.WOLF)
        last = wolves[1] & fox if len(wolves) > 1 else 0
        at_parity = 0
        for k, worlds in enumerate(wolves):
            if k and len(self.alive) == 2 * k + 2:
                at_parity = worlds & fox
        risks = {}
        for target in self.alive:
            wolf = idx.mask(target, Role.WOLF)
            human = ~(wolf | idx.mask(target, Role.FOX))
            risks[target] = ExecutionRisk(self._mass(last & wolf), self._mass(at_parity & human))
        return risks

    def allows(self, assignment: Mapping[int, Role]) -> bool:
        return bool(self._possible & _matches(self._index, assignment))

    def possible_roles(self, seat: int) -> frozenset[Role]:
        return frozenset(r for r in Role if self._possible & self._index.mask(seat, r))

    def _mass(self, mask: int) -> float:
        if not mask or not mask & self._possible:
            return 0.0
        mass = fsum((bits & mask).bit_count() * weight for bits, weight in self._groups)
        return min(1.0, mass)

    @cached_property
    def _marginals(self):
        # Scoped to a single immutable posterior. No global cache retaining
        # role masks or private observations between games or replay versions.
        return {}

    def _one(self, seat: int, role: Role) -> float:
        mask = self._index.mask(seat, role)
        key = seat, role
        if key not in self._marginals:
            self._marginals[key] = self._mass(mask)
        return self._marginals[key]

    def probability(self, assignment: Mapping[int, Role]) -> float:
        """Joint probability of all supplied seat-role pairs holding together."""
        if len(assignment) == 1:
            return self._one(*next(iter(assignment.items())))
        return self._mass(_matches(self._index, assignment))

    def distribution(self, seat: int) -> dict[Role, float]:
        return {r: self._one(seat, r) for r in Role}

    def hostility(self, seat: int) -> float:
        """Probability of a wolf, its helper, or a fox. A bat is separate."""
        mask = 0
        for role in (Role.WOLF, Role.MADMAN, Role.SPY, Role.FOX):
            mask |= self._index.mask(seat, role)
        return self._mass(mask)

    def living_counts(self, role: Role) -> dict[int, float]:
        """Probability distribution of the number of surviving holders of a role."""
        return {
            n: self._mass(bits)
            for n, bits in enumerate(counts(self._index, self.alive, role))
            if bits & self._possible
        }

    def sample(self, rng: Random) -> tuple[Role, ...]:
        """Draw a coherent full roster, preserving correlations between seats."""
        groups = [bits for bits, _ in self._groups]
        weights = [bits.bit_count() * weight for bits, weight in self._groups]
        bits = rng.choices(groups, weights=weights)[0]
        return self._index.roster(_select(bits, rng.randrange(bits.bit_count())))


def _weighted_groups(
    idx: RosterIndex, possible: int, spy_rate: float, evidence: Iterable[Evidence],
    reports: list[tuple[int, float]],
) -> tuple[tuple[int, float], ...]:
    # Group by additive log weights instead of keeping a float per full assignment.
    scores = {0: possible}
    seen: dict[str, Evidence] = {}
    # A score bucket holds a full-width bitset. Keep the number of distinct
    # sums bounded even if a caller supplies exponentially growing points.
    spread = 0
    factors = []
    for item in evidence:
        if not item.source or type(item.points) is not int or not item.assignment:
            raise ValueError("evidence needs a source, assignment and integer points")
        if item.source in seen:
            if seen[item.source] != item:
                raise ValueError("conflicting evidence from the same source")
            continue
        seen[item.source] = item
        matches = _matches(idx, item.assignment)
        if not possible & matches or not possible & ~matches:
            continue
        spread += abs(item.points)
        if spread > 128:
            raise ValueError("combined absolute evidence exceeds 128 points")
        factors.append((matches, item.points))

    # Factors are bounded by the number of speakers and pairs, independent of
    # replay length. Keep the caller's evidence budget separate.
    for matches, points in factors + reports:
        if not possible & matches or not possible & ~matches:
            continue
        updated = {}
        for score, bits in scores.items():
            # Both parts are subsets of a positive bitset. Avoid rebuilding
            # an unbounded negative complement for every score bucket.
            subset = bits & matches
            for shift, part in ((0, bits ^ subset), (points, subset)):
                if part:
                    key = score + shift
                    updated[key] = updated.get(key, 0) | part
        scores = updated

    # A private role request can override even a 0% or 100% F setting. Once
    # only one roster type is possible, condition on it regardless of the prior.
    if possible & idx.spy and possible & ~idx.spy:
        priors = ((idx.spy, spy_rate), (~idx.spy, 1 - spy_rate))
    else:
        priors = ((idx.all, 1.0),)
    weighted = [
        (bits & mask, score + log2(prior))
        for score, bits in scores.items()
        for mask, prior in priors if prior and bits & mask
    ]
    peak = max(score for _, score in weighted)
    raw = [(bits, 2.0 ** (score - peak)) for bits, score in weighted]
    total = fsum(bits.bit_count() * weight for bits, weight in raw)
    return tuple((bits, weight / total) for bits, weight in raw)


_ACTOR = {
    Ability.ATTACK: Role.WOLF,
    Ability.DIVINE: Role.SEER,
    Ability.GUARD: Role.HUNTER,
    Ability.MEDIUM: Role.MEDIUM,
    Ability.REVIVE: Role.MAGICIAN,
    Ability.DEPART: Role.SPY,
}


def infer(
    view: View, *, evidence: Iterable[Evidence] = (), use_claims: bool = True,
    use_votes: bool = True, use_rebuttals: bool = True, use_intents: bool = True,
    use_lines: bool = True, omit_testimony: int | None = None,
) -> Belief:
    """Replay a snapshot using only observed facts and public rules."""
    if not isinstance(view, View):
        raise TypeError("pass a public or seat-specific View")
    idx = index(view.variant)
    possible = idx.all
    deductions = []

    def apply(mask: int, reason: str) -> None:
        nonlocal possible
        narrowed = possible & mask
        if not narrowed:
            raise Contradiction(f"no legal roster after {reason}")
        if narrowed != possible:
            deductions.append(Deduction(reason, possible.bit_count(), narrowed.bit_count()))
            possible = narrowed

    for seat, role in view.known_roles:
        apply(idx.mask(seat, role), f"seat {seat} known as {role.value}")
    orders: dict[int, dict[Ability, Action]] = {}
    for event in view.private:
        if view.seat is None:
            raise Contradiction("public observer cannot have private actions")
        if isinstance(event, Whisper):
            apply(idx.mask(event.actor, Role.WOLF), "whisper author")
            continue
        night = orders.setdefault(event.night, {})
        if event.ability in night:
            raise Contradiction("duplicate ability on one night")
        night[event.ability] = event
        apply(idx.mask(view.seat, _ACTOR[event.ability]), "own ability")

    # A player who returned from the dead retains the same card. Replay all
    # earlier parity checks, since a game cannot pass through a terminal board.
    alive = frozenset(range(10))
    for i, event in enumerate(view.events):
        if isinstance(event, Dawn):
            actions = orders.pop(event.day - 1, {})
            for reading in actions.values():
                if reading.ability in (Ability.DIVINE, Ability.MEDIUM):
                    wolves = idx.mask(reading.target, Role.WOLF)
                    apply(
                        wolves if reading.is_wolf else ~wolves,
                        f"night {reading.night} {reading.ability.value} on seat {reading.target}",
                    )
            apply(
                night_mask(idx, view.variant, alive, event, actions, view.seat, view.rules),
                f"dawn {event.day}",
            )
            alive -= frozenset(event.missing)
            if event.revived is not None:
                alive |= {event.revived}
        elif isinstance(event, Ballot) and event.executed is not None:
            if event.executed not in alive:
                raise Contradiction("executed seat is not alive")
            alive -= {event.executed}
        else:
            continue
        side = None
        if i == len(view.events) - 1 and view.outcome is not None:
            side = view.outcome.side
        apply(status_mask(idx, alive, side), f"day {event.day} after {type(event).__name__}")
    if orders or alive != view.alive:
        raise Contradiction("unmatched night actions or inconsistent living seats")
    reports, support = testimony(idx, view, omit=omit_testimony) if use_claims else ([], {})
    votes, reasons = vote_factors(idx, view.events, view.seat, use_claims) if use_votes else ([], ())
    evidence = tuple(evidence)
    groups = _weighted_groups(idx, possible, view.rules.spy_rate, evidence, reports + votes)
    prior = Belief(possible.bit_count(), tuple(deductions), alive, idx, possible, groups,
                   tuple(support.items()), reasons)
    factors, assessments = [], ()
    if use_rebuttals and any(isinstance(e, Speech) and e.rebuttal for e in view.events):
        factors, assessments = reassess(view, prior, use_claims=use_claims, use_votes=use_votes)
    # Neither a reaction nor an inferred motive can corroborate another
    # interpretation of the same exchange. Start both from the baseline.
    intents = ()
    if use_intents and use_claims and use_votes:
        adjustments, intents = read_intents(view, prior)
        factors.extend(adjustments)
    lines = ()
    if use_lines and use_claims and use_votes:
        adjustments, lines = read_lines(view, prior, intents)
        factors.extend(adjustments)
    if factors:
        groups = _weighted_groups(idx, possible, view.rules.spy_rate, evidence, reports + votes + factors)
    return replace(prior, _groups=groups, assessments=assessments, intents=intents, lines=lines)
