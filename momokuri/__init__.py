"""Ten-seat Momokuri game engine, with no third-party dependencies."""

from ._tactics import FoxPlan
from .claims import active_claims, records
from .events import (
    Ability, Action, Ballot, Claim, Dawn, Howl, Phase, ReasonKind, Silence, Speech, View,
    VoteReason, Whisper,
)
from .game import Game
from .inference import Belief, Contradiction, Deduction, Evidence, ExecutionRisk, infer
from .night import Cause, NightReport, Rules
from .outcome import Outcome, Preference, Side, evaluate
from .roles import Role, deal
from .strategy import Decision, Move, Option, decide
from .talk import propose_claim, propose_nomination, propose_statement
from .votes import vote_reasons

__all__ = [
    "ReasonKind", "VoteReason", "vote_reasons",
    "propose_claim", "propose_nomination", "propose_statement",
    "Claim", "active_claims", "records",
    "Decision", "FoxPlan", "Move", "Option", "decide",
    "Belief", "Contradiction", "Deduction", "Evidence", "ExecutionRisk", "infer",
    "Ability", "Action", "Ballot", "Cause", "Dawn", "Game", "Howl",
    "NightReport", "Outcome", "Phase", "Preference", "Role", "Rules",
    "Side", "Silence", "Speech", "View", "Whisper", "deal", "evaluate",
]
