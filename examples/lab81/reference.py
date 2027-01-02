"""Sealed, independent evaluation games from the complete Phase 76 engine."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse
import time
import json

from momokuri.events import Phase, Ballot
from momokuri.inference import infer
from momokuri.perspective import perspective
from momokuri.record import Record
from momokuri.roles import Role
from momokuri.session import _event

BASE = "momokuri-76.1"


def collect(task):
    folder, v, seed, samples = task
    path = folder/f"{v}-{seed}-{samples}.json"
    if path.exists():
        return path.name
    t = time.perf_counter()
    r = Record(variant=v, seed=seed, human=None, samples=samples, version=BASE)
    g = r.session.game
    rounds = []
    for _ in range(500):
        if g.outcome:
            break
        if g.phase == Phase.VOTING and g.round == 1:
            view = g.view()
            belief = r._run(infer,view)
            board = r._run(perspective,view)
            rounds.append(dict(day=view.day, alive=sorted(view.alive),
                               history=[_event(e) for e in view.events],
                               wolf=[belief.probability({i:Role.WOLF}) for i in range(10)],
                               vote=[board.observer(i).votes if i in view.alive else [0.]*10
                                     for i in range(10)]))
        r.act(dict(type="step"))
    if not g.outcome:
        raise RuntimeError("incomplete game")
    votes = {b.day:b.votes for b in g.view().events if isinstance(b,Ballot) and b.round==1}
    d = dict(record=r.export(), rounds=rounds, votes=votes, roles=g.roles,
             side=g.outcome.side, seconds=time.perf_counter()-t)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d,allow_nan=False))
    tmp.replace(path)
    return path.name


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--start",type=int,default=811000)
    p.add_argument("--blocks",type=int,default=12)
    p.add_argument("--samples",type=int,default=4)
    a = p.parse_args()
    a.folder.mkdir(exist_ok=True, parents=True)
    tasks = [(a.folder,"ABCF"[i%4],a.start+i,a.samples) for i in range(a.blocks*4)]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        for i,path in enumerate(pool.map(collect,tasks),1):
            print(i,path,flush=True)
