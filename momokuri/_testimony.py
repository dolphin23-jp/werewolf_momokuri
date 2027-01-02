"""Soft support for a speaker's complete, currently active claim."""

from functools import lru_cache
from itertools import combinations

from ._constraints import night_mask
from ._rosters import RosterIndex
from .claims import records
from .events import Ability, Action, Ballot, Claim, Dawn, View
from .night import Rules
from .roles import Role


@lru_cache(maxsize=256)
def _compatible(
    idx: RosterIndex, variant: str, rules: Rules, seat: int | None,
    alive: frozenset[int], executed: int | None, dawn: Dawn, private: tuple[Action, ...],
    claims: tuple[tuple[int, Claim], ...],
) -> int:
    """Can the reported actions and the observer's own orders explain one dawn?"""
    mask = idx.all
    reports = []
    for actor, claim in claims:
        target = claim.target
        if actor not in alive:
            return 0
        if claim.role is Role.MEDIUM:
            if target != executed:
                return 0
        else:
            ability = {
                Role.SEER: Ability.DIVINE, Role.HUNTER: Ability.GUARD, Role.MAGICIAN: Ability.REVIVE,
            }[claim.role]
            if (target in alive) == (ability is Ability.REVIVE):
                return 0
            reports.append((actor, Action(claim.night, ability, target, claim.is_wolf)))
        if claim.is_wolf is not None:
            wolves = idx.mask(target, Role.WOLF)
            mask &= wolves if claim.is_wolf else ~wolves
    if reports:
        orders = {a.ability: a for a in private}
        mask &= night_mask(idx, variant, alive, dawn, orders, seat, rules, reports=tuple(reports))
    return mask


def testimony(
    idx: RosterIndex, view: View, *, omit=None,
) -> tuple[list[tuple[int, int]], dict[int, int]]:
    """Return soft weights and worlds consistent with each speaker's full story."""
    ledger = records(view.events)
    ledger.pop(omit, None)
    if not ledger:
        return [], {}
    nights = {}
    alive, executed = frozenset(range(10)), None
    for event in view.events:
        if isinstance(event, Ballot) and event.executed is not None:
            executed = event.executed
            alive -= {executed}
        if isinstance(event, Dawn):
            night = event.day - 1
            own = tuple(a for a in view.private if isinstance(a, Action) and a.night == night)
            nights[night] = (alive, executed, event, own)
            alive -= set(event.missing)
            if event.revived is not None:
                alive |= {event.revived}
            executed = None

    def compatible(night, *reports):
        return _compatible(idx, view.variant, view.rules, view.seat, *nights[night], reports)

    factors = []
    multiple = []
    support = {}
    seers = []
    for actor, claims in ledger.items():
        if actor == view.seat:
            continue  # Never persuade yourself with a bluff.
        role = claims[0].role
        honest = idx.mask(actor, role)
        reported = {}
        for claim in claims:
            if claim.night is None:
                continue
            # Identical repeats were collapsed by records(). Two different
            # answers for the same night cannot both be a genuine reading.
            if claim.night in reported or claim.night not in nights:
                honest = 0
                break
            reported[claim.night] = (actor, claim)
            honest &= compatible(claim.night, (actor, claim))

        # One source, one credibility bonus. A black result makes a more
        # specific prediction than a white one. Do not stack repeated reports.
        strength = 4 + bool(reported) + 2 * any(c.is_wolf for c in claims)
        support[actor] = honest
        factors.append((honest, strength))
        if role in (Role.SEER, Role.MEDIUM, Role.HUNTER, Role.MAGICIAN):
            bluffer = (idx.mask(actor, Role.WOLF) | idx.mask(actor, Role.SPY)
                       | idx.mask(actor, Role.MADMAN) | idx.mask(actor, Role.FOX))
            factors.append((bluffer, 1))
        if role is Role.SEER:
            # A full fake seer diary is more likely from an adversary than
            # from an ordinary villager. Keep room for village bluffs.
            factors.append((honest | bluffer, 2))
            strength += 2
            wolf = idx.mask(actor, Role.WOLF)
            seers.append(wolf)
            # An early white from a fake seer can be cover. It does not
            # clear the target, nor does a black preclude an allied pair.
            for claim in claims:
                if claim.night == 1 and claim.is_wolf is False:
                    factors.append((wolf & idx.mask(claim.target, Role.WOLF), 1))
                    break
        if honest and (view.variant, role) in (("A", Role.SEER), ("F", Role.HUNTER)):
            multiple.append((honest, strength, reported))

    # Usually only one wolf takes the seer cover. This is a tendency,
    # never a hard rule, and a second genuine seer remains possible in A.
    if len(seers) > 1:
        both = 0
        for a, b in combinations(seers, 2):
            both |= a & b
        factors.append((both, -3))

    # Both seers in A (or both hunters in F) may hold the claimed cards,
    # yet their two reports together may fail to explain the curse or save.
    # In that case credit at most one source, once for the entire history.
    for (a, pa, left), (b, pb, right) in combinations(multiple, 2):
        conflict = 0
        for night in left.keys() & right.keys():
            conflict |= (a & b) & ~compatible(night, left[night], right[night])
        if conflict:
            factors.append((conflict, -min(pa, pb)))
    return factors, support
