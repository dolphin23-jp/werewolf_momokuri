"""Matched human interventions. Never infer a treatment effect from one ballot."""
import argparse
from copy import deepcopy
from pathlib import Path

from examples.continuation_trial import save
from examples.debate_trial import checkpoint
from momokuri import debate
from momokuri.events import Phase, Speech
from momokuri.persuasion import Objection
from momokuri.record import Record


def proposal(variant="A", seed=1):
    r = Record(variant=variant, human=1, seed=seed, requested="villager", samples=1)
    r.act(dict(type="step"))
    while not r.session._done and r.session.game.phase == Phase.DAY:
        r.act(dict(type="step"))
        e = r.session.game.view().events[-1]
        if isinstance(e, Speech) and e.argument:
            return r
    raise ValueError("Expected a proposal")


def fork(record, *, text=None, concern=None, source=None):
    r = deepcopy(record)
    if text:
        r.act(dict(type="speak", text=text))
    else:
        opts = r._run(debate.choices, r.session._ai_view(1))
        i = next(i for i, a in enumerate(opts) if isinstance(a, Objection)
                 and (a.concern, a.source) == (concern, source))
        r.act(dict(type="argue", index=i))
    r.act(dict(type="step"))
    return r


def finish(r):
    s = r.session
    g = s.game
    while not g.outcome:
        if g.phase == Phase.DAY and s._done:
            r.act(dict(type="end_day"))
        elif g.phase == Phase.VOTING and 1 in g.alive and g.view(1).own_vote is None:
            r.act(dict(type="vote", target=2 if 2 in g.alive else min(g.alive-{1})))
        else:
            r.act(dict(type="step"))
    assert Record.restore(r.export()).export() == r.export()


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    r = proposal()
    save(r, folder/"phase64-A-debate.json")
    for concern, source in [("source", 5), ("source", 2), ("safety", None)]:
        x = fork(r, concern=concern, source=source)
        print(concern, source, x.session.game.view().events[-1].text)

    r = checkpoint("C", 5, samples=1)
    save(r, folder/"phase64-C-stance.json")
    for text in ("席7を信じたい", "席7が少し気になる"):
        x = fork(r, text=text)
        print(text, x.session.game.view().events[-1].text)
        print(x.session._predictions[0])
        if x.session.game.view().events[-1].argument.kind == "verify":
            y = fork(x, concern="honest", source=7)
            print(y.session.game.view().events[-1].text)
    finish(x)
    save(x, folder/"phase64-C-review.json")
    print(x._run(x.session.state)["review"]["persuasion"][0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
