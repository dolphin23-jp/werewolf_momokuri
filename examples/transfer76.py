"""Run both releases on fresh deals. Compare forecasts on *the same* 76 ballots."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from math import log
from pathlib import Path
from statistics import mean

from momokuri.events import Ballot
from momokuri.record import Record, FORMAT, PHASE68


def play(task):
    root, variant, seed, version = task
    r = Record(variant=variant, human=None, seed=seed, samples=1, version=version)
    game = r.session.game
    for _ in range(500):
        if game.outcome:
            break
        r.act(dict(type="step"))
    if not game.outcome:
        raise RuntimeError("incomplete hand")
    path = root/f"{variant}-{seed}-{version}.json"
    path.write_text(json.dumps({"record": r.export()}, allow_nan=False))
    ballots = [e.votes for e in game.view().events if isinstance(e,Ballot) and e.round==1]
    d = dict(seed=seed, variant=variant, side=game.outcome.side, ballots=ballots)
    if version == FORMAT:
        review = r._run(r.session.state)["review"]["calibration"]
        rows = review["rows"]
        d.update(model=review["model"], n=len(rows))
        for k in ("before","after"):
            d[k] = dict(brier=mean(t[k]["brier"] for t in rows),
                        logloss=mean(-log(max(t[k]["assigned"],1e-15)) for t in rows))
    print(path.name,flush=True)
    return d


def run(root,start,blocks,workers):
    root.mkdir(parents=True,exist_ok=True)
    tasks = [(root,"ABCF"[i%4],start+i,v) for i in range(4*blocks) for v in (FORMAT,PHASE68)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        data = list(pool.map(play,tasks))
    games = data[::2]
    for new,old in zip(games,data[1::2]):
        new["old_side"] = old["side"]
        # Only the opening ballot has a guaranteed common history.
        new["opening_changes"] = sum(t != dict(old["ballots"][0])[i] for i,t in new.pop("ballots")[0])
    results = {which:{metric:mean(g[which][metric] for g in games) for metric in ("brier","logloss")}
               for which in ("before","after")}
    print(results,flush=True)
    (root/"transfer.json").write_text(json.dumps(dict(results,games=games),indent=2)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--start",type=int,default=761000)
    p.add_argument("--blocks",type=int,default=3)
    args = p.parse_args()
    run(args.folder,args.start,args.blocks,args.workers)
