"""Logical constraints on initial rosters, expressed as sets of bits.

A bit survives a night iff *some* legal choice of unobserved actions produces
the observed dawn. Multiple explanations of one dawn do not multiply its weight.
"""

from collections.abc import Iterable
from functools import lru_cache

from ._rosters import RosterIndex
from .events import Ability, Action, Dawn
from .night import Rules
from .outcome import Side, winning_side
from .roles import Role


def among(idx: RosterIndex, seats: Iterable[int], role: Role) -> int:
    bits = 0
    for seat in seats:
        bits |= idx.mask(seat, role)
    return bits


def counts(idx: RosterIndex, seats: Iterable[int], role: Role) -> list[int]:
    """Partition rosters by how many of these seats have the specified role."""
    bins = [idx.all]
    for seat in seats:
        matches = idx.mask(seat, role)
        carry = 0
        for n, bits in enumerate(bins):
            bins[n] = (bits & ~matches) | carry
            carry = bits & matches
        if carry:
            bins.append(carry)
    return bins


@lru_cache(maxsize=64)
def status_mask(idx: RosterIndex, alive: frozenset[int], side: Side | None) -> int:
    """Every intermediate board must still be playable, including after a vote."""
    fox = among(idx, alive, Role.FOX)
    result = 0
    for wolves, bits in enumerate(counts(idx, alive, Role.WOLF)):
        for foxes, present in ((0, bits & ~fox), (1, bits & fox)):
            if winning_side(len(alive), wolves, foxes) is side:
                result |= present
    return result


def _revival(
    idx: RosterIndex, alive: frozenset[int], dawn: Dawn, order: Action | None,
    seat: int | None, rules: Rules,
) -> int:
    dead = frozenset(range(10)) - alive
    revived = dawn.revived
    if dawn.day < 4 or not dead:
        return idx.all if revived is None and order is None else 0

    def rate(i: int) -> float:
        return rules.first_revival_rate if i == 0 else rules.revival_rate

    magicians = among(idx, alive, Role.MAGICIAN)
    own = idx.mask(seat, Role.MAGICIAN) if seat is not None and seat in alive else 0
    if order is not None:
        if order.target not in dead:
            return 0
        if revived is not None:
            return own if revived == order.target and rate(revived) > 0 else 0
        return own if rate(order.target) < 1 else 0

    # With no personal order, only somebody else can have revived a player.
    if revived is not None:
        return magicians & ~own if revived in dead and rate(revived) > 0 else 0
    if rules.allow_skip_revival:
        return idx.all
    if all(rate(i) == 1 for i in dead):
        return idx.all & ~magicians
    return idx.all & ~own


def night_mask(
    idx: RosterIndex,
    variant: str,
    alive: frozenset[int],
    dawn: Dawn,
    orders: dict[Ability, Action],
    seat: int | None,
    rules: Rules,
    *,
    reports: tuple[tuple[int, Action], ...] = (),
) -> int:
    """Include optional hypothetical public orders alongside the observer's."""
    missing = frozenset(dawn.missing)
    if not missing <= alive or len(missing) != len(dawn.missing) or len(missing) > 3:
        return 0
    first = dawn.day == 2
    attack = orders.get(Ability.ATTACK)
    target = attack.target if attack else None
    if first:
        if target not in (None, 0):
            return 0
        target = 0
    if target is not None and target not in alive:
        return 0

    # B has no hunter, fox, spy or magician. If the intended target is
    # unknown, any eligible victim could have been attacked directly.
    if variant == "B":
        if len(missing) != 1 or dawn.revived is not None:
            return 0
        victim = next(iter(missing))
        if target is not None and target != victim:
            return idx.mask(target, Role.NOBLE) & idx.mask(victim, Role.SLAVE)
        protected = idx.mask(victim, Role.NOBLE) & among(idx, alive, Role.SLAVE)
        return idx.all & ~(idx.mask(victim, Role.WOLF) | protected)

    valid = idx.all & ~among(idx, missing, Role.WOLF)
    if variant == "C":
        reviver, revival = seat, orders.get(Ability.REVIVE)
        for actor, action in reports:
            if action.ability is Ability.REVIVE:
                reviver, revival = actor, action
        valid &= _revival(idx, alive, dawn, revival, reviver, rules)
    elif dawn.revived is not None:
        return 0

    # Every living fox in the missing set must have been divined. Unknown
    # seers may aim elsewhere. A known reading cannot spare a living fox.
    known = list(reports) + [(seat, order) for order in orders.values()]
    divinations = {i: a.target for i, a in known if a.ability is Ability.DIVINE}
    for divined in divinations.values():
        if divined not in missing:
            valid &= ~idx.mask(divined, Role.FOX)
    can_curse = among(idx, alive - divinations.keys(), Role.SEER)

    guards = {i: a.target for i, a in known if a.ability is Ability.GUARD}
    free_hunters = alive - guards.keys()
    if first:
        blocked = idx.mask(0, Role.FOX)
    elif target is None:
        # At least two humans are alive on every nonterminal board. A free
        # hunter can cover another human, or a wolf can aim at a living fox.
        blocked = among(idx, alive, Role.FOX) | among(idx, free_hunters, Role.HUNTER)
        for guarded in guards.values():
            blocked |= idx.all & ~idx.mask(guarded, Role.WOLF)
    else:
        valid &= ~idx.mask(target, Role.WOLF)
        blocked = idx.mask(target, Role.FOX) | among(idx, free_hunters - {target}, Role.HUNTER)
        if target in guards.values():
            blocked = idx.all

    # Choose zero or one curse and zero or one departure. At most one
    # remaining person can have died from the attack itself.
    exit_action = orders.get(Ability.DEPART)
    possible = 0
    for cursed in (None, *missing):
        bits = valid
        if cursed is not None:
            bits &= idx.mask(cursed, Role.FOX)
            if cursed not in divinations.values():
                bits &= can_curse
        if not bits:
            continue
        rest = missing - {cursed}
        for left in (None, *rest):
            if exit_action and exit_action.target != left:
                continue
            branch = bits
            if left is not None:
                if first or variant != "F" or (left == seat and not exit_action):
                    continue
                branch &= idx.mask(left, Role.SPY)
            victims = rest - {left}
            if not victims:
                if left is not None and rules.departure_before_attack and target in (None, left):
                    possible |= branch
                else:
                    possible |= branch & blocked
            elif len(victims) == 1:
                victim = next(iter(victims))
                if target in (None, victim) and victim not in guards.values():
                    possible |= branch & ~idx.mask(victim, Role.FOX)
    return possible
