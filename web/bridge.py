"""Worker-only entry point. No JS interop or executable input in player commands."""

import json

from momokuri import Role
from momokuri.session import Session

_session = None


def dispatch(raw):
    global _session
    command = json.loads(raw)
    if command["type"] == "start":
        role = command.get("requested")
        _session = Session(variant=command["variant"], seed=command["seed"],
                           human=command.get("human"), requested=Role(role) if role else None,
                           samples=command.get("samples", 4))
    else:
        _session.act(command)
    return json.dumps(_session.state(), separators=(",", ":"), ensure_ascii=False)
