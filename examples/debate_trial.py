"""Export a human decision point and compare answers at the same public prefix."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from momokuri import debate
from momokuri.events import Ballot, Phase, Speech
from momokuri.record import Record


def checkpoint(variant="C", seed=0, target=2, samples=4):
    r = Record(variant=variant, seed=seed, human=1, requested="villager", samples=samples)
    r.act(dict(type="step"))
    g = r.session.game
    if not {1, target} <= g.alive or g.phase != Phase.DAY:
        raise ValueError("初朝に本人と提案先の両方が生存する局面を指定してください。")
    r.act(dict(type="speak", text=f"席{target}に投票する"))
    while g.phase == Phase.DAY and not r.session._done:
        r.act(dict(type="step"))
        e = g.view().events[-1]
        if isinstance(e, Speech) and e.argument and g.phase == Phase.DAY:
            return r
    raise ValueError("初朝に進行の議論が発生しませんでした。")


def branch(record, index, target):
    trial = deepcopy(record)
    session = trial.session
    g = session.game
    n = len(g.view().events)
    start = g.minutes
    if index is not None:
        trial.act(dict(type="argue", index=index))
    cost = start - g.minutes
    while g.phase == Phase.DAY and not session._done:
        trial.act(dict(type="step"))
    if g.phase == Phase.DAY:
        trial.act(dict(type="end_day"))
    trial.act(dict(type="vote", target=target))
    events = g.view().events[n:]
    ballot = next(e for e in events if isinstance(e, Ballot))
    return dict(cost=cost, discussion=[(e.actor, e.text) for e in events if isinstance(e, Speech)
                                      and e.argument], votes=dict(ballot.votes),
                executed=ballot.executed, adjustments=[
                    (d["actor"], a["target"], a["delta"])
                    for d in session._decisions for a in d["adjustments"] if a["code"] == "debate"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--variant", choices=list("ABCF"), default="C")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--target", type=int, default=2)
    p.add_argument("--samples", type=int, choices=range(1, 5), default=4)
    p.add_argument("--save", type=Path)
    p.add_argument("--compare", action="store_true")
    args = p.parse_args()
    record = checkpoint(args.variant, args.seed, args.target, args.samples)
    if args.save:
        args.save.write_text(json.dumps(dict(record=record.export()), indent=2), encoding="utf-8")
    view = record.session._ai_view(1)
    print(json.dumps(dict(question=view.events[-1].text,
                          options=[debate.render(view, a) for a in debate.choices(view)]), ensure_ascii=False))
    if args.compare:
        for index in [None, *range(len(debate.choices(view)))]:
            print(json.dumps(dict(index=index, **branch(record, index, args.target)), ensure_ascii=False),
                  flush=True)
