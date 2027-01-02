"""Reproduce interactive cases with normal player inputs, including a two-day plan."""
import argparse
from pathlib import Path

from examples.continuation_trial import save, start
from examples.debate_trial import checkpoint
from momokuri import debate
from momokuri.events import Phase, Speech
from momokuri.record import Record


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    r = Record(variant="A", human=1, seed=1, requested="villager", samples=1)
    r.act(dict(type="step"))
    while not r.session._done:
        r.act(dict(type="step"))
        e = r.session.game.view().events[-1]
        if isinstance(e, Speech) and e.argument and e.argument.kind == "challenge":
            save(r, folder/"phase60-A-defence.json")
            r.act(dict(type="step"))
            assert r.session.game.view().events[-1].argument.kind == "defend"
            print(r.session.game.view().events[-1].text, flush=True)
            break
    else:
        raise ValueError("Expected an objection")
    r, i = start("B")
    r.act(dict(type="argue", index=i))
    r.act(dict(type="step"))
    save(r, folder/"phase60-B-reply.json")
    r, i = start("C")
    r.act(dict(type="argue", index=i))
    s = r.session
    while s.game.day <= 3 and not s.game.outcome:
        g = s.game
        if g.phase == Phase.DAY and s._done:
            r.act(dict(type="end_day"))
        elif g.phase == Phase.VOTING and 1 in g.alive and g.view(1).own_vote is None:
            r.act(dict(type="vote", target=2 if 2 in g.alive else min(g.alive-{1})))
        else:
            r.act(dict(type="step"))
            e = g.view().events[-1]
            if (g.phase == Phase.DAY and g.day == 3 and isinstance(e, Speech)
                    and e.argument and e.argument.kind == "verify"):
                save(r, folder/"phase60-C-objection.json")
                for _ in range(2):
                    r.act(dict(type="step"))
                    print(g.view().events[-1].text, flush=True)
                break
    else:
        raise ValueError("Expected a third-day proposal")

    r = checkpoint("C", 10, samples=1)
    s = r.session
    g = s.game
    choices = r._run(debate.choices, s._ai_view(1))
    index = next(i for i,a in enumerate(choices) if a.kind == "inspect" and a.target == 7)
    r.act(dict(type="argue", index=index))
    print(g.view().events[-1].text, flush=True)
    r.act(dict(type="end_day"))
    while g.phase == Phase.VOTING:
        r.act(dict(type="vote", target=7))
    save(r, folder/"phase60-C-night.json")
    while not g.outcome:
        if g.phase == Phase.DAY and s._done:
            r.act(dict(type="end_day"))
        elif g.phase == Phase.VOTING and 1 in g.alive and g.view(1).own_vote is None:
            r.act(dict(type="vote", target=min(g.alive-{1})))
        else:
            r.act(dict(type="step"))
            e = g.view().events[-1]
            if isinstance(e, Speech) and "昨日の#" in e.text:
                print(e.text, flush=True)
    save(r, folder/"phase60-C-review.json")
    for d in s._decisions:
        review = d.get("revision", {})
        if "night_plan" in review:
            print(d["actor"], d["kind"], review["night_plan"], d["target"], flush=True)
        if review.get("followup"):
            print(d["actor"], review["followup"][0]["text"], flush=True)
    assert Record.restore(r.export()).export() == r.export()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
