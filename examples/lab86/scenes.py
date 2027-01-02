"""Collect playable snapshots. No future ballots, private roles of others or results."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
from momokuri import debate
from momokuri.events import Phase, Speech
from momokuri.neural import observe
from momokuri.perspective import perspective
from momokuri.record import Record
from momokuri.session import _event

BASE = "momokuri-76.1"


def checkpoint(variant, seed, day, turns, samples=2):
    r = Record(
        variant=variant, seed=seed, human=1, requested="villager", samples=samples, version=BASE
    )
    s = r.session
    g = s.game
    for _ in range(200):
        if g.outcome or 1 not in g.alive or g.day > day:
            return None
        if g.phase == Phase.DAY:
            if g.day == day:
                speeches = [e for e in g.view().events if isinstance(e, Speech) and e.day == day]
                if speeches and (
                    s._done
                    or sum(bool(e.argument) for e in speeches) >= turns
                    or len(speeches) >= 10
                    or g.minutes <= 240
                ):
                    return r if g.minutes >= 120 else None
            if s._done:
                r.act(dict(type="end_day"))
                continue
        if g.phase == Phase.VOTING:
            if g.day == day:
                return None
            choice = r._run(s._choice, s._ai_view(1))
            r.act(dict(type="vote", target=choice.target))
        else:
            r.act(dict(type="step"))
    raise RuntimeError("no decision point")


def describe(r):
    g = r.session.game
    view = r.session._ai_view(1)
    public = replace(g.view(), phase=Phase.VOTING, minutes=0, participant=1)
    board = perspective(public)
    shadow = observe(public, board, board.public_wolf, 1)
    options = [debate.render(view, a) for a in debate.choices(view)]
    return dict(
        record=r.export(),
        variant=view.variant,
        day=view.day,
        minutes=view.minutes,
        alive=sorted(view.alive),
        events=[_event(e) for e in view.events],
        options=options,
        base=shadow["wolf"],
        adjusted=shadow["adjusted"],
        pressure=board.pressure,
    )


def collect(task):
    root, v, seed, day, turns, samples = task
    path = root / f"{v}-{seed}.json"
    if not path.exists():
        r = checkpoint(v, seed, day, turns, samples)
        data = r._run(describe, r) if r else None
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
        tmp.replace(path)
    return path.name


def gather(root, blocks, workers, start=861000, samples=2):
    root.mkdir(exist_ok=True, parents=True)
    config = root / "study.meta"
    settings = dict(version=BASE, samples=samples, start=start)
    if config.exists() and json.loads(config.read_text()) != settings:
        raise ValueError("use another folder when changing samples or start")
    config.write_text(json.dumps(settings))
    tasks = [
        (root, v, start + 4 * n + j, 3 if n % 3 == 2 else 2, 1 + n % 2, samples)
        for n in range(blocks)
        for j, v in enumerate("ABCF")
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, path in enumerate(pool.map(collect, tasks), 1):
            print(i, path, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--blocks", type=int, default=18)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--start", type=int, default=861000)
    p.add_argument("--samples", type=int, default=2, choices=(2, 4))
    a = p.parse_args()
    gather(a.folder, a.blocks, a.workers, a.start, a.samples)
