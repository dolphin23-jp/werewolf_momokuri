"""Immutable per-seat snapshots. Public events carry no hidden cause or actual role."""

from dataclasses import dataclass
from enum import StrEnum, auto

from .night import Rules
from .outcome import Outcome
from .roles import Role


class Phase(StrEnum):
    NIGHT = auto()
    DAY = auto()
    VOTING = auto()
    ENDED = auto()


@dataclass(frozen=True)
class Dawn:
    day: int
    missing: tuple[int, ...]  # Deaths and departures are indistinguishable in public.
    revived: int | None


@dataclass(frozen=True)
class Ballot:
    day: int
    round: int
    votes: tuple[tuple[int, int], ...]
    executed: int | None


@dataclass(frozen=True)
class Speech:
    day: int
    actor: int
    text: str
    minutes: int


@dataclass(frozen=True)
class Silence:
    day: int


@dataclass(frozen=True)
class Howl:
    night: int


@dataclass(frozen=True)
class Whisper:
    night: int
    actor: int
    text: str


class Ability(StrEnum):
    DIVINE = auto()
    MEDIUM = auto()
    GUARD = auto()
    ATTACK = auto()
    REVIVE = auto()
    DEPART = auto()


@dataclass(frozen=True)
class Action:
    night: int
    ability: Ability
    target: int
    is_wolf: bool | None = None  # Only a seer or medium gets a reading.


@dataclass(frozen=True)
class View:
    variant: str
    day: int
    phase: Phase
    alive: frozenset[int]
    minutes: int
    round: int
    events: tuple[Dawn | Ballot | Speech | Silence | Howl, ...]
    seat: int | None
    known_roles: tuple[tuple[int, Role], ...]
    private: tuple[Action | Whisper, ...]
    own_vote: int | None
    requested_silence: bool
    outcome: Outcome | None
    rules: Rules = Rules()  # Public configuration only, never the role request.
