"""Worker-only entry point. No executable input or imported board state."""

import json

from momokuri.record import Record

_record = None


def dispatch(raw, progress=None):
    global _record
    command = json.loads(raw)
    kind = command["type"]
    if kind == "frame":
        state = _record.frame(command["index"], command.get("seat"), command.get("reveal", False))
        result = {"state": state}
    else:
        if kind == "start":
            _record = Record(variant=command["variant"], seed=command["seed"],
                             human=command.get("human"), requested=command.get("requested") or None,
                             samples=command.get("samples", 4))
        elif kind == "restore":
            _record = Record.restore(command["record"], progress)
        elif kind != "result":
            _record.act(command)
        result = {"state": _record.session.state(), "record": _record.export()}
    return json.dumps(result, separators=(",", ":"), ensure_ascii=False)
