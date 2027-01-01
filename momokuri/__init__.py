"""Ten-seat Momokuri game engine, with no third-party dependencies."""

from .events import Ability, Action, Ballot, Dawn, Howl, Phase, Silence, Speech, View, Whisper
from .game import Game
from .inference import Belief, Contradiction, Deduction, Evidence, infer
from .night import Cause, NightReport, Rules
from .outcome import Outcome, Preference, Side, evaluate
from .roles import Role, deal
from .strategy import Decision, Move, Option, decide

__all__ = [
    "Decision", "Move", "Option", "decide",
    "Belief", "Contradiction", "Deduction", "Evidence", "infer",
    "Ability", "Action", "Ballot", "Cause", "Dawn", "Game", "Howl",
    "NightReport", "Outcome", "Phase", "Preference", "Role", "Rules",
    "Side", "Silence", "Speech", "View", "Whisper", "deal", "evaluate",
]
