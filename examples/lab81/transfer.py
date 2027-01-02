"""Test a frozen network against the expensive production AI on the same prefixes."""
import argparse
import json
from pathlib import Path
from statistics import mean

import numpy as np

from momokuri.events import (Argument,Ballot,Claim,Dawn,Dialogue,DialogueKind,Howl,
                              Phase,Silence,Speech,View,VoteReason,Rebuttal)
from momokuri.neural import predict
from momokuri.public_graph import encode
from momokuri.record import _checksum
from momokuri.roles import Role, validate_roster
from .reference import BASE
from .gather import digest

GRID = (0.,.05,.10,.20,.35,.50,1.)


def unpack(raw):
    d = raw.copy()
    kind = d.pop("type")
    if kind!="speech":
        return {"ballot":Ballot,"dawn":Dawn,"howl":Howl,"silence":Silence}[kind](**d)
    for key,cls in (("argument",Argument),("reason",VoteReason),("rebuttal",Rebuttal)):
        if d.get(key):
            d[key] = cls(**{k:v for k,v in d[key].items() if k in cls.__dataclass_fields__})
    if d.get("claim"):
        c = d["claim"]
        d["claim"] = Claim(**dict(c,role=Role(c["role"])))
    if d.get("dialogue"):
        c = d["dialogue"]
        d["dialogue"] = Dialogue(**dict(c,kind=DialogueKind(c["kind"])))
    return Speech(**d)


def restore(v,t):
    return View(v,t["day"],Phase.VOTING,frozenset(t["alive"]),0,1,
                tuple(map(unpack,t["history"])),None,(),(),None,False,None)


def game(path,v,seed,models):
    g = json.loads(path.read_text())
    journal = g["record"]
    if (journal["format"]!=BASE or journal["setup"]["seed"]!=seed or
            journal["setup"]["variant"]!=v or journal["setup"]["samples"]!=4 or
            journal["setup"]["human"] is not None or journal["position"][1]!="ended" or
            journal["checksum"]!=_checksum({k:a for k,a in journal.items() if k!="checksum"})):
        raise ValueError("invalid reference")
    validate_roster(v,tuple(map(Role,g["roles"])))
    result = []
    for t in g["rounds"]:
        graph = encode(restore(v,t))
        preds = dict(base=t,**{k:predict(graph,m) for k,m in models.items()})
        votes = dict(g["votes"][str(t["day"])])
        if sorted(votes)!=t["alive"]:
            raise ValueError("incorrect vote labels")
        for i in t["alive"]:
            result.append(([int(g["roles"][i]==Role.WOLF),votes[i]],
                           {k:[p["wolf"][i],*p["vote"][i]] for k,p in preds.items()}))
    return (np.array([r[0] for r in result]),
            {k:np.array([r[1][k] for r in result]) for k in ("base","linear","graph")})


def measure(g,key="base",alpha=(0.,0.)):
    y,probs = g
    if key=="blend":
        weight = np.array([alpha[0]]+[alpha[1]]*10)
        p = probs["base"]*(1-weight)+probs["graph"]*weight
    else:
        p = probs[key]
    w,v = p[:,0],p[:,1:]
    truth = np.eye(10)[y[:,1]]
    top = v==v.max(1,keepdims=True)
    return dict(wolf_loss=float(-np.log(np.maximum(np.where(y[:,0],w,1-w),1e-15)).mean()),
                vote_loss=float(-np.log(np.maximum((v*truth).sum(1),1e-15)).mean()),
                wolf_brier=float(((y[:,0]-w)**2).mean()),
                vote_brier=float(((v-truth)**2).sum(1).mean()),
                vote_hit=float(((top*truth).sum(1)/top.sum(1)).mean()))


def average(rows):
    return {k:mean(r[k] for r in rows) for k in rows[0]}


def interval(delta):
    a = np.asarray(delta).reshape(-1,4)
    ix = np.random.default_rng(81).integers(len(a),size=(4000,len(a),4))
    return np.quantile(a[ix,np.arange(4)].mean(axis=(1,2)),[.025,.975]).tolist()


def evaluate(folder,out,fast,start,blocks,valid):
    manifest = json.loads((fast/"manifest.json").read_text())
    train = json.loads((out/"training.json").read_text())
    if digest(fast/"manifest.json")!=train["manifest"]:
        raise ValueError("unmatched training data")
    if (valid<=0 or blocks<=valid or
            max(start,manifest["start"]) < min(start+4*blocks,manifest["start"]+sum(manifest["sizes"]))):
        raise ValueError("use disjoint seeds and positive split sizes")
    models = {k:json.loads((out/f"portable-{k}.json").read_text()) for k in ("linear","graph")}
    def load(i):
        v,s = "ABCF"[i%4],start+i
        return game(folder/f"{v}-{s}-4.json",v,s,models)
    dev = [load(i) for i in range(4*valid)]
    scores = [average([measure(g,"blend",(a,a)) for g in dev]) for a in GRID]
    alpha = [GRID[min(range(len(GRID)),key=lambda i:scores[i][task+"_loss"])] for task in ("wolf","vote")]
    test = [load(i) for i in range(4*valid,4*blocks)]
    actual = {k:[measure(g,k,alpha) for g in test] for k in ("base","linear","graph","blend")}
    results = {}
    for key,data in actual.items():
        by_variant = {v:average(data[i::4]) for i,v in enumerate("ABCF")}
        ci = {task:interval([b[task]-r[task] for b,r in zip(actual["base"],data)])
              for task in ("wolf_loss","vote_loss")}
        results[key] = dict(average=average(data),by_variant=by_variant,interval=ci)
        print(key,results[key]["average"],ci,flush=True)
    result = dict(models={k:m["id"] for k,m in models.items()},start=start,valid=len(dev),
                  test=len(test),observations=sum(len(g[0]) for g in test),
                  grid=GRID,scores=scores,alpha=alpha,results=results,games=actual)
    print("blend",alpha)
    (out/"transfer.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("fast",type=Path)
    p.add_argument("--start",type=int,default=811000)
    p.add_argument("--blocks",type=int,default=12)
    p.add_argument("--valid",type=int,default=4)
    a = p.parse_args()
    evaluate(a.folder,a.out,a.fast,a.start,a.blocks,a.valid)
