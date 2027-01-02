"""Offline (1+1) evolution. Paired whole games, including dialogue and nights.

Only one team varies in a pair. A winner stays in the pool; a tie leaves the
parent intact. No research move is exported as a normal replay or browser AI.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from math import fsum
from pathlib import Path
from random import Random

from examples.league import TEAMS
from momokuri.ballot import remember
from momokuri.debate import public
from momokuri.events import Phase
from momokuri.inference import infer
from momokuri.learning import PAIR, PUBLIC, candidates, features
from momokuri.perspective import perspective
from momokuri.record import Record, FORMAT
from momokuri.outcome import Side


def rerank(view, choice, w):
    """26 public features + this actor's own recommendation and rollout win rate."""
    v = public(view)
    x = features(v, perspective(v, learned=False), infer(v))
    vectors = {x["ids"][j]:row for j,row in candidates(x,x["ids"].index(view.seat))}
    def score(o):
        row = (*vectors[o.target], int(o.target == choice.target), o.win)
        return fsum(a*b for a,b in zip(row,w,strict=True))
    ranking = tuple(sorted(choice.ranking,key=score,reverse=True))
    if ranking[0].target == choice.target:
        return choice
    memory = remember(view,ranking[0].target,"experiment",ranking,None,choice.plan)
    return replace(choice,ranking=ranking,criterion="experiment",memory=memory,review=None)


def duel(task):
    variant,seed,policies = task
    r = Record(variant=variant, seed=seed, samples=1, human=None, version=FORMAT)
    session = r.session
    normal = session._choice
    changes = []

    def choose(view):
        decision = normal(view)
        if view.phase != Phase.VOTING or view.round != 1 or decision is None:
            return decision
        role = dict(view.known_roles)[view.seat]
        for name,w in policies.items():
            if w is not None and role in TEAMS[name]:
                alternative = rerank(view, decision, w)
                if alternative.target != decision.target:
                    changes.append([view.day,view.seat,decision.target,alternative.target])
                return alternative
        return decision

    # Local research adapter; never patch global Session methods or ship the journal.
    session._choice = choose
    for _ in range(500):
        if session.game.outcome:
            return dict(side=session.game.outcome.side,changes=changes)
        r.act({"type":"step"})
    raise RuntimeError("incomplete hand")


def utility(side,team):
    return 0 if side==Side.DRAW else (1 if side==team else -1)


def match(pool,team,parent,child,opponent,start,blocks):
    rival = "wolves" if team=="village" else "village"
    tasks = [("ABCF"[i%4], start+i, {team:w,rival:opponent})
             for i in range(4*blocks) for w in (parent,child)]
    results = list(pool.map(duel,tasks))
    pairs = [dict(variant=v,seed=s,parent=a,child=b,
                  gain=utility(b["side"],team)-utility(a["side"],team))
             for (v,s,_),a,b in zip(tasks[::2],results[::2],results[1::2],strict=True)]
    return dict(team=team,parent=parent,child=child,rival=opponent,
                pairs=pairs,gain=sum(p["gain"] for p in pairs)/len(pairs))


def run(path,start,blocks,generations,workers,report):
    if (min(blocks,generations,workers)<1 or start < 0 or start+4*blocks*(generations+1)>2**32
            or set(range(start,start+4*blocks*(generations+1))).intersection(
                seed for group in report["splits"].values() for seed in group)):
        raise ValueError("expected positive sizes and fresh seeds")
    rng = Random(start)
    track = dict(version=FORMAT, start=start, blocks=blocks, generations=[], test=[])
    champion = {t:None for t in TEAMS}
    archive = {t:[None] for t in TEAMS}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n in range(generations):
            team,rival = ("village","wolves") if n%2==0 else ("wolves","village")
            parent = champion[team]
            if n < 2:
                # First try a short-horizon proposal. Later mutations depend on
                # which parent survived the completed games.
                child = next(row["weights"] for row in report["league"]["trace"] if row["team"]==team)+[0.,0.]
            else:
                center = parent or [0.]*(len(PAIR)+len(PUBLIC))+[1.,0.]
                child = [v+rng.gauss(0,.3) for v in center]
            opponent = champion[rival] if n%3 != 2 else rng.choice(archive[rival])
            result = match(pool,team,parent,child,opponent,start+n*4*blocks,blocks)
            archive[team].append(child)
            if result["gain"] > 0:
                champion[team] = child
            track["generations"].append(result)
            print(n+1, team, result["gain"],flush=True)
        # Each selected team faces unmodified 76 opponents on unseen deals.
        # No further mutations, including when the result is negative.
        track["champions"] = champion
        for team,w in champion.items():
            if w is not None:
                test = match(pool,team,None,w,None,start+generations*4*blocks,blocks)
                track["test"].append(test)
                print("test",team,test["gain"],flush=True)
    path.write_text(json.dumps(track,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path",type=Path)
    p.add_argument("--metrics",type=Path,default=Path("docs/metrics76.json"))
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--start",type=int,default=762000)
    p.add_argument("--blocks",type=int,default=1)
    p.add_argument("--generations",type=int,default=4)
    args = p.parse_args()
    run(args.path,args.start,args.blocks,args.generations,args.workers,json.loads(args.metrics.read_text()))
