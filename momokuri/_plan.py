"""Private decisions. Only the statement and its public citations may be shared."""

from dataclasses import KW_ONLY, dataclass
from enum import StrEnum, auto

from .events import VoteReason
from .intents import IntentRead


class Tactic(StrEnum):
    DEFEND = auto()
    BUS = auto()
    SPLIT = auto()
    DECOY = auto()


@dataclass(frozen=True)
class Plan:
    target: int
    text: str
    _: KW_ONLY
    tactic: Tactic | None = None
    focus: int | None = None
    trust: int | None = None
    reason: VoteReason | None = None
    previous: int | None = None
    read: IntentRead | None = None

    @property
    def cites(self) -> tuple[int, int] | None:
        return self.read.citation if self.read else None
