"""Role counts and seat assignments for the four ten-player variants."""

from collections import Counter
from enum import StrEnum, auto
from random import Random


class Role(StrEnum):
    VILLAGER = auto()
    WOLF = auto()
    SEER = auto()
    MEDIUM = auto()
    MADMAN = auto()
    HUNTER = auto()
    FOX = auto()
    BAT = auto()
    NOBLE = auto()
    SLAVE = auto()
    MAGICIAN = auto()
    SPY = auto()


_COMMON = (Role.VILLAGER, Role.VILLAGER, Role.WOLF, Role.WOLF, Role.SEER)
_EXTRA = {
    "A": (Role.SEER, Role.MADMAN, Role.HUNTER, Role.FOX, Role.BAT),
    "B": (Role.VILLAGER, Role.MEDIUM, Role.MADMAN, Role.NOBLE, Role.SLAVE),
    "C": (Role.MEDIUM, Role.MADMAN, Role.HUNTER, Role.FOX, Role.MAGICIAN),
    "F": (Role.MEDIUM, Role.HUNTER, Role.HUNTER, Role.FOX),
}


def _roster(variant: str, spy: bool) -> tuple[Role, ...]:
    if not isinstance(variant, str) or variant not in _EXTRA:
        raise ValueError("variant must be A, B, C or F")
    roles = _COMMON + _EXTRA[variant]
    if variant == "F":
        roles += (Role.SPY if spy else Role.MADMAN,)
    return roles


def validate_roster(variant: str, roles: tuple[Role, ...]) -> None:
    """Reject wrong counts, untyped roles, and a wolf in seat zero."""
    if not isinstance(roles, tuple) or not all(isinstance(r, Role) for r in roles):
        raise ValueError("roles must be a tuple of Role members")
    if Counter(roles) != Counter(_roster(variant, Role.SPY in roles)):
        raise ValueError(f"invalid role counts for variant {variant}")
    if roles[0] is Role.WOLF:
        raise ValueError("seat zero cannot be a wolf")


def deal(
    variant: str,
    rng: Random,
    *,
    requested: Role | None = None,
    seat: int = 1,
    spy_rate: float = 0.5,
) -> tuple[Role, ...]:
    """Deal uniformly within a roster, conditioning on seat zero and the request."""
    if not isinstance(rng, Random):
        raise ValueError("rng must be a random.Random instance")
    if type(seat) is not int or not 1 <= seat <= 9:
        raise ValueError("seat must be an integer from 1 through 9")
    if type(spy_rate) not in (int, float) or not 0 <= spy_rate <= 1:
        raise ValueError("spy_rate must be a probability")
    if requested is not None and not isinstance(requested, Role):
        raise ValueError("requested must be a Role or None")

    spy = requested is Role.SPY
    if variant == "F" and requested not in (Role.SPY, Role.MADMAN):
        spy = rng.random() < spy_rate
    deck = list(_roster(variant, spy))
    if requested is not None:
        if requested not in deck:
            raise ValueError(f"{requested} is unavailable in variant {variant}")
        deck.remove(requested)

    # Draw from individual eligible cards so repeated roles retain their weight.
    first = rng.choice([role for role in deck if role is not Role.WOLF])
    deck.remove(first)
    rng.shuffle(deck)
    deck.insert(0, first)
    if requested is not None:
        deck.insert(seat, requested)
    return tuple(deck)
