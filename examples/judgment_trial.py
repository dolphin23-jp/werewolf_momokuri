"""Paired tests of a proposal on one transcript. The player's actual vote stays fixed."""
import argparse
from copy import deepcopy
from dataclasses import asdict, replace
import json

from examples.debate_trial import checkpoint
from momokuri import debate, infer, judgment
from momokuri.events import Phase


def speaker_trial(record, index, listener, speakers):
    """Hold the listener's beliefs and original prefix fixed; vary attribution alone."""
    v = record.session._ai_view(listener)
    belief = infer(v)
    board = debate.routes(v, belief)
    trial = deepcopy(record)
    trial.act(dict(type="argue", index=index))
    after = trial.session._ai_view(listener)
    n, e = debate._turns(after)[-1]
    for i in speakers:
        if i not in v.alive or i in (listener, e.argument.target):
            continue
        message = replace(e, actor=i)
        changed = replace(after, events=after.events[:-1]+(message,))
        yield asdict(judgment.assess(changed, belief, board, n, message))


def election(record, index, target):
    trial = deepcopy(record)
    session = trial.session
    g = session.game
    n = len(g.view().events)
    if index is not None:
        trial.act(dict(type="argue", index=index))
    while g.phase == Phase.DAY and not session._done:
        trial.act(dict(type="step"))
    if g.phase == Phase.DAY:
        trial.act(dict(type="end_day"))
    trial.act(dict(type="vote", target=target))
    return dict(index=index, discussion=[(e.actor, e.text) for e in g.view().events[n:]
                                         if getattr(e, "argument", None)],
                comparisons=[dict(seat=d["actor"], with_weight=d["target"],
                                  without_weight=d["without_argument_weight"], judgments=d["judgments"])
                             for d in session._decisions if d.get("judgments")])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--variant", choices=list("ABCF"), default="C")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--target", type=int, default=2)
    p.add_argument("--listener", type=int, default=6)
    args = p.parse_args()
    r = checkpoint(args.variant, args.seed, args.target)
    options = r._run(debate.choices, r.session._ai_view(1))
    if args.listener not in r.session.game.alive or args.listener == 1:
        p.error("select a living AI listener")
    for i in [None, *range(len(options))]:
        result = election(r, i, args.target)
        if i is not None:
            result["attribution"] = list(speaker_trial(r, i, args.listener, range(10)))
        print(json.dumps(result, ensure_ascii=False), flush=True)
