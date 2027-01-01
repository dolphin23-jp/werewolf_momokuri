"""Private decisions. Only the statement and its public citations may be shared."""

from dataclasses import KW_ONLY, dataclass

from .events import Tactic, VoteReason
from .intents import IntentRead
from .lines import LineRead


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
    line: LineRead | None = None

    @property
    def cites(self) -> tuple[int, int] | None:
        reference = self.line or self.read
        return reference.citation if reference else None
