"""Runs in an isolated offline worker only after a reviewer requests a new branch."""

import json
from momokuri.record import Record
from momokuri.trial86 import play

_root = None


def dispatch(raw, progress):
    global _root
    data = json.loads(raw)
    journal = data["record"]
    if _root is None or _root.export() != journal:
        _root = Record.restore(journal, progress)
    results = []
    commands = data["commands"]
    for n, command in enumerate(commands):
        progress(n, len(commands))
        r, out = play(_root, data["target"], **command)
        out["resume"] = r.export()
        results.append(out)
    return json.dumps(dict(results=results), allow_nan=False)
