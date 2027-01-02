"""Export the human turn before an objection and the paired first-ballot results."""
import argparse
import json
from pathlib import Path

from examples.debate_trial import checkpoint
from momokuri import debate
from momokuri.events import Phase, Speech
from momokuri.record import Record


def save(r, path):
    data = r.export()
    path.write_text(json.dumps(dict(record=data), indent=2), encoding="utf8")


def start(variant):
    r = checkpoint(variant, {"B": 4, "C": 0}[variant], samples=2)
    view = r.session._ai_view(1)
    i = next(i for i, a in enumerate(r._run(debate.choices, view)) if a.kind == "verify")
    return r, i


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    r, i = start("B")
    save(r, folder/"phase56-B-raid.json")
    r.act(dict(type="argue", index=i))
    r.act(dict(type="step"))
    print(i, r.session.game.view().events[-1].text, flush=True)

    r, i = start("C")
    r.act(dict(type="argue", index=i))
    s = r.session
    g = s.game
    saved = False
    while not g.outcome:
        if g.phase == Phase.DAY and s._done:
            r.act(dict(type="end_day"))
        elif g.phase == Phase.VOTING and 1 in g.alive and g.view(1).own_vote is None:
            r.act(dict(type="vote", target=2 if 2 in g.alive else min(g.alive-{1})))
        else:
            r.act(dict(type="step"))
            e = g.view().events[-1]
            if g.phase == Phase.DAY and isinstance(e, Speech) and e.argument:
                print(e.day, e.actor, e.text, flush=True)
                if not saved and g.day >= 3 and e.argument.kind == "verify" and 1 in g.alive:
                    save(r, folder/"phase56-C-margin.json")
                    saved = True
    assert saved
    save(r, folder/"phase56-C-review.json")
    for d in r._run(s.state)["review"]["decisions"]:
        h = d.get("revision", {}).get("horizon")
        if h and "normal" in h and h["normal"] != d["target"]:
            print(d["day"], d["actor"], h["normal"], "->", d["target"], h["deals"],
                  [(x["target"], x["normal"], x["denial"]) for x in h["rows"]
                   if x["target"] in (d["target"], h["normal"])], flush=True)
    assert Record.restore(r.export()).export() == r.export()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
