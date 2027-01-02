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
class Claim:
    """Only the public assertion, with no indication of whether it is genuine."""

    role: Role
    night: int | None = None
    target: int | None = None
    is_wolf: bool | None = None
    retract: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.role, Role) or type(self.retract) is not bool:
            raise ValueError("invalid claim")
        if self.night is None and self.target is None and self.is_wolf is None:
            return
        if self.retract or self.role not in (Role.SEER, Role.MEDIUM, Role.HUNTER, Role.MAGICIAN):
            raise ValueError("this claim cannot include a result")
        earliest = {Role.SEER: 1, Role.MEDIUM: 2, Role.HUNTER: 2, Role.MAGICIAN: 3}
        if type(self.night) is not int or self.night < earliest[self.role]:
            raise ValueError("invalid night for this ability")
        if type(self.target) is not int or not 0 <= self.target < 10:
            raise ValueError("invalid target")
        if self.role in (Role.SEER, Role.MEDIUM):
            if type(self.is_wolf) is not bool:
                raise ValueError("reading must specify black or white")
        elif self.is_wolf is not None:
            raise ValueError("only readings have a black or white result")


class ReasonKind(StrEnum):
    MISMATCH = auto()
    BLACK_DODGE = auto()
    WHITE_VOTE = auto()
    RESCUE = auto()


@dataclass(frozen=True)
class VoteReason:
    """A public citation. Actor is the voter, target the actual recipient.

    Other is the proposed or previous target, when relevant. No hidden card,
    probability, or inferred intention is part of the citation.
    """

    kind: ReasonKind
    day: int
    round: int
    actor: int
    target: int
    other: int | None = None


class RebuttalKind(StrEnum):
    RETURN = auto()
    EARLIER = auto()
    BREAK_TIE = auto()
    NON_WOLF = auto()
    FOLLOW_BLACK = auto()
    CONTESTED = auto()
    OPENING_FOX = auto()
    LAST_WOLF = auto()
    CHANGE = auto()
    WHITE_REPORT = auto()
    MEDIUM_REPORT = auto()


@dataclass(frozen=True)
class Rebuttal:
    """Reply to a one-based Speech number within this day, not an event index."""

    reply_to: int
    kind: RebuttalKind
    source: int | None = None  # Seat whose report is being cited.
    round: int | None = None  # Another round of the challenged ballot.


class DialogueKind(StrEnum):
    ASK = auto()
    WHY = auto()
    BALLOT = auto()
    OPINION = auto()
    VOTE = auto()
    DIVINE = auto()
    GUARD = auto()
    REVIVE = auto()
    ANSWER = auto()
    REFUSE = auto()
    AGREE = auto()
    DISSENT = auto()
    COUNTER = auto()
    WITHDRAW = auto()
    NOMINATE = auto()
    FOLLOW = auto()
    SUSPECT = auto()
    SUPPORT = auto()
    FOX = auto()
    PP = auto()


@dataclass(frozen=True)
class Dialogue:
    """A public question, request, appeal or reply. No hidden orders or reasons."""

    kind: DialogueKind
    to: int | None = None
    target: int | None = None
    reply_to: int | None = None  # One-based speech number within the same day.


@dataclass(frozen=True)
class Argument:
    """A public comparison. Neither an order nor a voting promise."""
    kind: str
    target: int
    alternative: int
    probe: int | None = None
    reply_to: int | None = None
    witness: int | None = None


@dataclass(frozen=True)
class Speech:
    day: int
    actor: int
    text: str
    minutes: int
    claim: Claim | None = None
    nomination: int | None = None
    reason: VoteReason | None = None
    rebuttal: Rebuttal | None = None
    trust: int | None = None  # Explicit public endorsement, never a private score.
    cites: tuple[int, int] | None = None  # Day and one-based speech number of a questioned proposal.
    dialogue: Dialogue | None = None
    argument: Argument | None = None


@dataclass(frozen=True)
class Silence:
    day: int


@dataclass(frozen=True)
class Howl:
    night: int


class Tactic(StrEnum):
    RALLY = auto()
    DEFEND = auto()
    BUS = auto()
    SPLIT = auto()
    DECOY = auto()
    DISTANCE = auto()
    FEUD = auto()


@dataclass(frozen=True)
class Whisper:
    night: int
    actor: int
    text: str
    fake_seer: int | None = None
    play: Tactic | None = None  # Optional private agreement for the following day.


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
class VoteMemory:
    """One seat's private review and a separately composed public account."""
    day: int
    round: int
    target: int
    proposal: int | None
    private_reason: str
    account: str
    cover: bool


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
    vote_memory: tuple[VoteMemory, ...] = ()
    participant: int | None = None  # Public controller seat, never a role or an order.
