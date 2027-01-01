"""Immutable coefficients for an FO policy. Old journals keep their own policy."""
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Village:
    wolf: int = 3
    helper: int = 1
    hunter: int = 1
    seer: int = 2


@dataclass(frozen=True)
class Pack:
    ambiguity: int = 1
    disrupt: int = 3
    oracle: int = 4
    hunter: int = 3


@dataclass(frozen=True)
class Policy:
    village: Village = Village()
    pack: Pack | None = Pack()


# None restores Phase 30. Policy(pack=None) isolates Phase 31.
BASE = Policy()
# Reproduce with python3 -m examples.evolve --json training.json
CHALLENGER = Policy(Village(wolf=1, helper=3, hunter=4, seer=5), Pack())
# Phase 33 full-discussion playoffs retained the incumbent. Freeze for replays.
CHAMPION = BASE
policy = ContextVar("phase33", default=CHAMPION)
