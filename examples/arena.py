"""Collect complete hands; attach labels strictly after the public snapshot."""
from concurrent.futures import ProcessPoolExecutor
import argparse
import json
from pathlib import Path

from momokuri.events import Phase, Ballot
from momokuri.inference import infer
from momokuri.learning import SCHEMA, features
from momokuri.perspective import perspective
from momokuri.record import Record

BASE = "momokuri-68.1"


def play(variant, seed, version=BASE, samples=1):
    r = Record(variant=variant, seed=seed, samples=samples, human=None, version=version)
    g = r.session.game
    rounds = []
    for _ in range(500):
        if g.outcome:
            break
        before = g.phase == Phase.VOTING and g.round == 1
        if before:
            view = g.view()
            board = r._run(perspective, view)
            x = features(view, board, r._run(infer, view))
        r.act({"type":"step"})
        if before:
            ballot = g.view().events[-1]
            if not isinstance(ballot, Ballot) or ballot.round != 1 or ballot.day != x["day"]:
                raise RuntimeError("missing first ballot")
            votes = dict(ballot.votes)
            rounds.append(dict(x=x, votes=[votes[i] for i in x["ids"]]))
    if not g.outcome:
        raise RuntimeError("game did not terminate")
    return dict(schema=SCHEMA, variant=variant, seed=seed, version=version, samples=samples,
                rounds=rounds, roles=list(g.roles), winners=sorted(g.outcome.winners),
                side=g.outcome.side, record=r.export())


def collect(task):
    root, variant, seed = task
    path = root/f"{variant}-{seed}.json"
    if not path.exists():
        d = play(variant, seed)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, separators=(",",":"), allow_nan=False))
        tmp.replace(path)
    return path.name


def gather(root, start, blocks, workers):
    root.mkdir(exist_ok=True, parents=True)
    tasks = [(root,v,start+n*4+j) for n in range(blocks) for j,v in enumerate("ABCF")]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i,name in enumerate(pool.map(collect,tasks), 1):
            print(f"{i}/{len(tasks)} {name}", flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--start", type=int, default=760000)
    p.add_argument("--blocks", type=int, default=22)
    p.add_argument("--workers", type=int, default=4)
    args=p.parse_args()
    gather(args.folder, args.start, args.blocks, args.workers)
