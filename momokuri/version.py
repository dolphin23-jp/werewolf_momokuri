"""Keep the rules of a saved session local to that session."""
from contextvars import ContextVar

legacy = ContextVar("phase11", default=False)

# Phase 11 and 15 journals must keep their original ballots and dialogue.
modern = ContextVar("phase21", default=True)

# Keep earlier journals reproducible even when sessions are interleaved.
advanced = ContextVar("phase29", default=True)

discovery = ContextVar("phase30", default=True)

# Opt in for 38.1 journals. Historical training scripts use the earlier policy.
research = ContextVar("phase38", default=False)

audited = ContextVar("phase41", default=True)

integrated = ContextVar("phase40", default=True)

# One release for the public commitment ledger and shared rollout actions.
coordinated = ContextVar("phase43", default=True)

# New journal scheduler. Historical batch benchmarks keep their old turn order.
debating = ContextVar("phase47", default=False)

judging = ContextVar("phase50", default=False)

learning = ContextVar("phase76", default=False)

skeptical = ContextVar("phase68", default=False)

persuading = ContextVar("phase64", default=False)

deliberating = ContextVar("phase60", default=False)

planning = ContextVar("phase56", default=False)

revising = ContextVar("phase53", default=False)
