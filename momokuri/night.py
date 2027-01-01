"""Night resolution. Validate the whole order against the start-of-night board."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum, auto
from random import Random

from .roles import Role


@dataclass(frozen=True)
class Rules:
    """Tunable assumptions for details not specified by the original tables."""

    spy_rate: float = 0.5
    revival_rate: float = 0.3
    first_revival_rate: float = 0.6
    allow_skip_revival: bool = True
    departure_before_attack: bool = False

    def __post_init__(self) -> None:
        for p in (self.spy_rate, self.revival_rate, self.first_revival_rate):
            if type(p) not in (int, float) or not 0 <= p <= 1:
                raise ValueError("probabilities must be in [0, 1]")
        if type(self.allow_skip_revival) is not bool or type(self.departure_before_attack) is not bool:
            raise ValueError("rule switches must be booleans")


class Cause(StrEnum):
    ATTACK = auto()
    SUBSTITUTE = auto()
    CURSE = auto()


@dataclass(frozen=True)
class NightReport:
    """Controller-only record. Never give this object to a playing seat."""

    night: int
    attack: int
    divinations: tuple[tuple[int, int], ...]
    guards: tuple[tuple[int, int], ...]
    revival_target: int | None
    departure_requested: bool
    deaths: tuple[tuple[int, Cause], ...]
    revived: int | None
    departed: int | None


def _orders(
    actors: set[int],
    orders: Mapping[int, int] | None,
    alive: frozenset[int],
    ability: str,
) -> tuple[tuple[int, int], ...]:
    if orders is None:
        orders = {}
    if not isinstance(orders, Mapping) or set(orders) != actors:
        raise ValueError(f"{ability}: expected one order per active seat")
    for actor, target in orders.items():
        if type(actor) is not int or type(target) is not int or target not in alive or actor == target:
            raise ValueError(f"{ability}: choose another living seat")
    return tuple(sorted(orders.items()))


def resolve(
    roles: tuple[Role, ...],
    alive: frozenset[int],
    night: int,
    rules: Rules,
    rng: Random,
    *,
    attack: int | None,
    divinations: Mapping[int, int] | None,
    guards: Mapping[int, int] | None,
    revive: int | None,
    depart: bool,
) -> NightReport:
    def actors(role: Role) -> set[int]:
        return {i for i in alive if roles[i] is role}

    if night == 1:
        if attack is None:
            attack = 0
        if attack != 0:
            raise ValueError("the first attack must target seat 0")
    if type(attack) is not int or attack not in alive or roles[attack] is Role.WOLF:
        raise ValueError("attack must target a living non-wolf")
    readings = _orders(actors(Role.SEER), divinations, alive, "divine")
    hunters = actors(Role.HUNTER) if night >= 2 else set()
    protections = _orders(hunters, guards, alive, "guard")

    # Only C can revive. A departed spy (F) can never be a revival target.
    can_revive = night >= 3 and bool(actors(Role.MAGICIAN)) and len(alive) < len(roles)
    if revive is not None:
        if not can_revive or type(revive) is not int or revive not in range(len(roles)) or revive in alive:
            raise ValueError("revival requires a magician and a previously dead seat from night 3")
    elif can_revive and not rules.allow_skip_revival:
        raise ValueError("choose a revival target")
    spy = next(iter(actors(Role.SPY)), None)
    if type(depart) is not bool or (depart and (night < 2 or spy is None)):
        raise ValueError("only a living spy can depart from night 2")

    # All actors alive at dusk get their action, including a seer killed tonight.
    deaths, departed = casualties(roles, alive, readings, protections, attack, spy, depart, rules)
    revived = None
    if revive is not None:
        p = rules.first_revival_rate if revive == 0 else rules.revival_rate
        if rng.random() < p:
            revived = revive
    return NightReport(
        night, attack, readings, protections, revive, depart,
        tuple(sorted(deaths.items())), revived, departed,
    )


def casualties(roles, alive, readings, protections, attack, spy, depart, rules):
    """Simultaneous deterministic part shared with the adversarial search."""
    deaths = {t: Cause.CURSE for _, t in readings if roles[t] is Role.FOX}
    protected = any(t == attack for _, t in protections)
    left_first = depart and spy == attack and rules.departure_before_attack
    if not protected and not left_first and roles[attack] is not Role.FOX:
        slave = next((i for i in alive if roles[i] is Role.SLAVE), None)
        if roles[attack] is Role.NOBLE and slave is not None:
            deaths[slave] = Cause.SUBSTITUTE
        else:
            deaths[attack] = Cause.ATTACK
    departed = spy if depart and spy not in deaths else None

    return deaths, departed
