"""Worker-only entry point. No executable input or imported board state."""

import json

from momokuri.record import Record, FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33, PHASE30, PHASE29, PHASE21
from momokuri.dialogue import parse_dialogue, _render

_record = None


def dispatch(raw, progress=None):
    global _record
    command = json.loads(raw)
    kind = command["type"]
    if kind == "interpret":
        # Read-only feedback. No action, bookmark or effect on the clock.
        preview = {}
        if _record and _record.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33, PHASE30, PHASE29, PHASE21):
            session = _record.session
            view = session.game.view(session.human)
            try:
                msg = _record._run(parse_dialogue, view, command["text"])
                if msg:
                    _record._run(_render, view, msg)
                    preview = dict(kind=msg.kind, to=msg.to, target=msg.target)
            except ValueError as error:
                preview = {"message": str(error)}
        return json.dumps(dict(preview=preview, serial=command["serial"]))
    if kind == "frame":
        state = _record.frame(command["index"], command.get("seat"), command.get("reveal", False))
        result = {"state": state}
    else:
        if kind == "start":
            _record = Record(variant=command["variant"], seed=command["seed"],
                             human=command.get("human"), requested=command.get("requested") or None,
                             samples=command.get("samples", 4), history=command.get("history"))
        elif kind == "restore":
            _record = Record.restore(command["record"], progress)
        elif kind != "result":
            _record.act(command)
        result = {"state": _record._run(_record.session.state), "record": _record.export()}
    return json.dumps(result, separators=(",", ":"), ensure_ascii=False)
