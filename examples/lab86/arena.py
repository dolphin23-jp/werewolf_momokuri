"""Matched whole-game deviations by seat 1 (a villager). Research simulator only."""

from concurrent.futures import ProcessPoolExecutor
from copy import copy
import argparse
import json
from pathlib import Path
from random import Random
import time

from examples.lab81.fast import population
from momokuri.events import Phase
from momokuri.game import Game
from momokuri.roles import Role as R
from momokuri.session import _event

SCHEMA = "branches-86.1"
# Each split is a multiple of 8 deals. The last uses an unseen population.
SIZES = (4800, 800, 1600, 800)
START = 870000


def players(seed, style):
    bots = population(seed, style % 2)
    if style == 2:
        # External stress test: quieter, less inclined to follow nominations.
        for b in bots:
            b.social = b.rng.uniform(-0.4, 0.15)
            b.consistency *= 0.5
            b.disclose *= 0.7
    return bots


def refresh(g, bots, stream):
    """Align random draws again on each day/phase even after paths diverge."""
    for i, b in enumerate(bots):
        b.rng.seed(f"{stream}/{g.day}/{g.phase}/{g.round}/{i}")


def night(g, bots):
    orders = {r: {} for r in R}
    for i in sorted(g.alive):
        order = bots[i].night(g.view(i))
        if order is not None:
            orders[g.roles[i]][i] = order
    g.resolve_night(
        attack=next(iter(orders[R.WOLF].values())),
        divinations=orders[R.SEER],
        guards=orders[R.HUNTER],
        revive=next(iter(orders[R.MAGICIAN].values()), None),
        depart=any(orders[R.SPY].values()),
    )


def discuss(g, bots, stream, style, exclude=None):
    order = sorted(g.alive - {exclude})
    rng = Random(f"day/{stream}/{g.day}")
    rng.shuffle(order)
    for i in order:
        claim = bots[i].claim(g.view(i))
        if claim:
            g.claim(i, claim)
    rng.shuffle(order)
    for i in order:
        if rng.random() < (0.62, 0.33, 0.24)[style]:
            target = bots[i].target(g.view(i))
            g.nominate(i, target, "投票する" if rng.random() < 0.7 else "気になる")


def ballot(g, bots, seat_one=None):
    votes = [
        (i, seat_one if i == 1 and seat_one is not None else bots[i].target(g.view(i)))
        for i in sorted(g.alive)
    ]
    for i, t in votes:
        g.vote(i, t)
    return g.view().events[-1]


def finish(g, bots, stream, style):
    for _ in range(100):
        if g.outcome:
            return str(g.outcome.side)
        refresh(g, bots, stream)
        if g.phase == Phase.NIGHT:
            night(g, bots)
        elif g.phase == Phase.DAY:
            discuss(g, bots, stream, style)
            g.open_voting()
        else:
            ballot(g, bots)
    raise RuntimeError("non-terminating rollout")


def fork(g):
    # All event and memory entries are immutable. Keep lists, RNGs and orders local.
    h = copy(g)
    for k in ("_events", "reports", "_silent", "_votes"):
        setattr(h, k, getattr(g, k).copy())
    for k in ("_private", "_memory"):
        setattr(h, k, [row.copy() for row in getattr(g, k)])
    for k in ("_night_rng", "_display_rng"):
        rng = Random(0)
        rng.setstate(getattr(g, k).getstate())
        setattr(h, k, rng)
    return h


def position(seed, variant, style):
    g = Game(variant, seed=seed, seat=1, requested=R.VILLAGER)
    bots = players(seed, style)
    desired = 2 + (seed // 8) % 2
    while not g.outcome and 1 in g.alive:
        refresh(g, bots, seed)
        if g.phase == Phase.NIGHT:
            night(g, bots)
        elif g.phase == Phase.DAY:
            if g.day == desired:
                discuss(g, bots, seed, style, exclude=1)
                return g, bots
            discuss(g, bots, seed, style)
            g.open_voting()
        else:
            ballot(g, bots)
    return None


def branches(seed, style):
    v = "ABCF"[seed % 4]
    root = position(seed, v, style)
    if not root:
        return None
    g, bots = root
    view = g.view()
    # Retain the original lightweight actor's vote as an independent benchmark.
    baseline = bots[1].target(g.view(1))
    arms = []
    for t in sorted(view.alive - {1}):
        for speak in (False, True):
            h = fork(g)
            if speak:
                h.nominate(1, t, f"席{t}に投票する")
            h.open_voting()
            opponents = players(seed, style)
            for x, y in zip(opponents, bots):
                x.cover = y.cover
            refresh(h, opponents, seed)
            first = ballot(h, opponents, t)
            side = finish(h, opponents, seed, style)
            arms.append([t, int(speak), side, first.executed, list(first.votes)])
    return dict(
        seed=seed,
        variant=v,
        style=style,
        day=g.day,
        alive=sorted(g.alive),
        events=[_event(e) for e in view.events],
        baseline=baseline,
        arms=arms,
    )


def chunk(task):
    root, offset, count, external, start = task
    path = root / f"part-{offset:08}.jsonl"
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        with tmp.open("w") as f:
            for i in range(offset, offset + count):
                data = branches(start + i, 2 if external else (i // 4) % 2)
                f.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        tmp.replace(path)
    return count


def run(root, workers, sizes=SIZES, start=START):
    if start < 0 or start % 16:
        raise ValueError("start must be a nonnegative multiple of 16")
    if len(sizes) != 4 or min(sizes) <= 0 or any(n % 16 for n in sizes):
        raise ValueError("expected four positive splits of complete blocks of 16")
    root.mkdir(exist_ok=True, parents=True)
    meta = dict(schema=SCHEMA, start=start, sizes=list(sizes))
    config = root / "config.json"
    if config.exists() and json.loads(config.read_text()) != meta:
        raise ValueError("changed experiment, use another directory")
    config.write_text(json.dumps(meta))
    tasks = []
    offset = 0
    for i, n in enumerate(sizes):
        for j in range(0, n, 80):
            tasks.append((root, offset + j, min(n - j, 80), i == 3, start))
        offset += n
    t = time.monotonic()
    done = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for count in pool.map(chunk, tasks):
            done += count
            if done % 400 == 0 or done == offset:
                print(done, round(time.monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--sizes", type=int, nargs=4, default=SIZES)
    p.add_argument("--start", type=int, default=START)
    a = p.parse_args()
    run(a.folder, a.workers, a.sizes, a.start)
