"""Adjudicate a resolved board, keeping faction and individual wins separate."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum

from .roles import Role


class Side(StrEnum):
    VILLAGE = "village"
    WOLVES = "wolves"
    FOX = "fox"
    DRAW = "draw"


class Preference(IntEnum):
    LOSS = 0
    TEAM = 1  # A personal loss despite the faction winning.
    DRAW = 2
    WIN = 3


@dataclass(frozen=True)
class Outcome:
    side: Side
    winners: frozenset[int]
    preferences: tuple[Preference, ...]


def winning_side(population: int, wolves: int, foxes: int) -> Side | None:
    """Shared parity rule for the controller and hypothetical boards."""
    humans = population - wolves - foxes
    if 0 < wolves < humans:
        return None
    if foxes:
        return Side.FOX
    return Side.WOLVES if wolves else Side.VILLAGE


def evaluate(
    roles: tuple[Role, ...],
    alive: frozenset[int],
    departed: frozenset[int] = frozenset(),
    *,
    draw: bool = False,
) -> Outcome | None:
    """Return None while play continues. All seat indices include the first victim."""
    if draw:
        return Outcome(Side.DRAW, frozenset(), (Preference.DRAW,) * len(roles))

    living = [roles[i] for i in alive]
    side = winning_side(len(living), living.count(Role.WOLF), living.count(Role.FOX))
    if side is None:
        return None

    def preference(i: int, role: Role) -> Preference:
        if role is Role.BAT:
            return Preference.WIN if i in alive else Preference.LOSS
        if role is Role.FOX:
            return Preference.WIN if side is Side.FOX else Preference.LOSS
        if role in (Role.WOLF, Role.MADMAN, Role.SPY):
            if side is not Side.WOLVES:
                return Preference.LOSS
            if role is Role.SPY and i not in departed:
                return Preference.TEAM
        else:
            if side is not Side.VILLAGE:
                return Preference.LOSS
            if role is Role.SLAVE and Role.NOBLE in living:
                return Preference.TEAM
        return Preference.WIN

    preferences = tuple(preference(i, role) for i, role in enumerate(roles))
    winners = frozenset(i for i, pref in enumerate(preferences) if pref is Preference.WIN)
    return Outcome(side, winners, preferences)
