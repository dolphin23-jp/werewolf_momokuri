"""Keep the rules of a saved session local to that session."""
from contextvars import ContextVar

legacy = ContextVar("phase11", default=False)

# Phase 11 and 15 journals must keep their original ballots and dialogue.
modern = ContextVar("phase21", default=True)
