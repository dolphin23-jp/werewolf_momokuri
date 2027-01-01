"""Replay the same prefix with a withdrawal or a short neutral comment."""
import argparse
import json
from pathlib import Path

from momokuri.record import Record


def checkpoint(variant="C"):
    r = Record(variant=variant, seed={"C": 0, "B": 1}[variant], human=1, requested="villager", samples=2)
    r.act(dict(type="step"))
    r.act(dict(type="claim", role="seer", night=1, target=2, is_wolf=True))
    for _ in range(7 if variant == "C" else 4):
        r.act(dict(type="step"))
    return r


def branch(record, retract):
    trial = Record.restore(record.export())
    g = trial.session.game
    start = g.minutes
    trial.act(dict(type="claim", role="seer", retract=True) if retract else
              dict(type="speak", text="みんなの話を聞きたい。"))
    cost = start - g.minutes
    trial.act(dict(type="step"))
    return cost, g.view().events[-1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    parser.add_argument("--variant", choices=("B", "C"), default="C")
    args = parser.parse_args()
    record = checkpoint(args.variant)
    if args.save:
        args.save.write_text(json.dumps(dict(record=record.export()), indent=2), encoding="utf8")
    print(record.session.game.view().events[-1].text)
    for retract in (False, True):
        cost, reply = branch(record, retract)
        print("撤回" if retract else "中立", cost, reply.actor, reply.text)
