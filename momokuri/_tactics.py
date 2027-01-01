"""Seat-local endgame advice shared by speech, voting and forecasts."""

from dataclasses import dataclass

from .inference import Belief, ExecutionRisk
from .roles import Role


# A working threshold for endorsing a report or protecting a claimed role.
MIN_CREDIBILITY = 0.35


@dataclass(frozen=True)
class FoxPlan:
    hold: int
    target: int


def fox_plan(
    belief: Belief, *, voter: int | None = None,
    risks: dict[int, ExecutionRisk] | None = None,
) -> FoxPlan | None:
    """Look for an alternative to executing a likely last wolf.

    The public forecast has no voter. An acting seat must never propose
    itself, including a last wolf who wants the village to find the fox.
    """
    if len(belief.alive) < 4:
        return None
    if risks is None:
        risks = belief.execution_risks()
    hold = max(sorted(risks), key=lambda i: risks[i].last_wolf)
    danger = risks[hold]
    if danger.last_wolf < 0.30:
        return None
    # Avoid a different instant fox victory by handing the wolves parity.
    alternatives = [i for i in sorted(risks) if i not in (voter, hold)
                    and risks[i].fox_win + 0.15 < danger.fox_win]
    foxes = {i: belief.probability({i: Role.FOX}) for i in alternatives}
    if not foxes:
        return None
    target = max(foxes, key=lambda i: foxes[i] - risks[i].fox_win)
    if foxes[target] < 0.12:
        return None
    return FoxPlan(hold, target)
