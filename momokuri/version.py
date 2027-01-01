"""Keep the rules of a saved session local to that session."""
from contextvars import ContextVar

legacy = ContextVar("phase11", default=False)
