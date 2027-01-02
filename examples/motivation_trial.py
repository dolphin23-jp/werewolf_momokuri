"""Ablate the new policy at a fixed prefix, with identical per-seat seeds."""
import argparse
from pathlib import Path

from examples.persuasion_trial import checkpoint, finish, fork, save
from momokuri.events import Phase
from momokuri.record import Record
from momokuri.version import skeptical


def morning():
    r = Record(variant="B", seed=4, requested="villager", human=1, samples=1)
    for cmd in (dict(type="step"), dict(type="speak", text="席4に投票する"),
                dict(type="end_day"), dict(type="vote", target=3), dict(type="step")):
        r.act(cmd)
    assert r.session.game.day == 3 and r.session.game.phase == Phase.DAY
    return r


def compare(record):
    """Compare decisions, not results of diverging games or true mental states."""
    s = record.session
    def candidates(enabled):
        token = skeptical.set(enabled)
        try:
            return {i:s._choice(s._ai_view(i)) for i in sorted(s.game.alive-{1})}
        finally:
            skeptical.reset(token)
    before = record._run(candidates, False)
    after = record._run(candidates, True)
    return [(i, before[i].target, d.target, before[i].perspective.observer(1).votes[4],
             d.perspective.observer(1).votes[4]) for i, d in after.items()]


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    r = checkpoint("C", 5, samples=1)
    save(r, folder/"phase68-C-stance.json")
    for text in ("席2が少し気になる", "席2を信じたい"):
        x = fork(r, text=text)
        print(text, x.session.game.view().events[-1].text)
    r = fork(r, text="席7を信じたい")
    save(r, folder/"phase68-C-interest.json")
    x = fork(r, concern="motive", source=2)
    print(x.session.game.view().events[-1].text)

    r = morning()
    save(r, folder/"phase68-B-history.json")
    r = fork(r, text="席4に投票する")
    print(r.session.game.view().events[-1].text)
    r.act(dict(type="speak", text="席4に投票する"))
    for _ in range(4):
        r.act(dict(type="step"))
    r.act(dict(type="end_day"))
    print("actor, earlier choice, new choice, earlier prediction, new prediction")
    for row in compare(r):
        print(row)
    r.act(dict(type="vote", target=4))
    finish(r)
    save(r, folder/"phase68-B-review.json")
    print(r._run(r.session.state)["review"]["motives"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
