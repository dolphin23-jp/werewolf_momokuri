"""Paired human-seat interventions. Never pass the research snapshot to an AI."""
import argparse
from copy import deepcopy
import json

from momokuri.events import Ballot, Phase
from momokuri.record import Record


def branch(record, text, target, *, discussion=True):
    """Replay one input on an isolated copy, returning the first public ballot."""
    trial = deepcopy(record)
    session = trial.session
    game = session.game
    if game.phase != Phase.DAY or session.human not in game.alive:
        raise ValueError("expected a living participant during discussion")
    before = game.minutes
    if text is not None:
        trial.act(dict(type="speak", text=text))
    cost = before - game.minutes
    while discussion and game.phase == Phase.DAY and not trial._run(session.state)["discussion_done"]:
        trial.act(dict(type="step"))
    if game.phase == Phase.DAY:
        trial.act(dict(type="end_day"))
    trial.act(dict(type="vote", target=target))
    ballot = next(e for e in reversed(game.view().events) if isinstance(e, Ballot))
    return dict(text=text, cost=cost, executed=ballot.executed,
                votes={i: t for i, t in ballot.votes if i != session.human})


def compare(record, control, treatment, target, *, discussion=True):
    left, right = (branch(record, text, target, discussion=discussion)
                   for text in (control, treatment))
    a, b = left["votes"], right["votes"]
    return dict(version=record.version, setup=record.setup, control=left, treatment=right,
                changed=sum(a[i] != b[i] for i in a),
                toward=sum(a[i] != target == b[i] for i in a),
                away=sum(a[i] == target != b[i] for i in a))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=list("ABCF"), default="C")
    parser.add_argument("--seed", type=int, default=41000)
    parser.add_argument("--target", type=int, default=2)
    parser.add_argument("--control", default="皆の話を聞こう。")
    parser.add_argument("--treatment")
    parser.add_argument("--late", action="store_true", help="speak after AI discussion, then vote immediately")
    args = parser.parse_args()
    record = Record(variant=args.variant, seed=args.seed, human=1, requested="villager")
    record.act(dict(type="step"))
    if args.late:
        while record.session.game.phase == Phase.DAY and not record._run(record.session.state)["discussion_done"]:
            record.act(dict(type="step"))
    result = compare(record, args.control, args.treatment or f"席{args.target}を吊ろう",
                     args.target, discussion=not args.late)
    print(json.dumps(result, ensure_ascii=False, indent=2))
