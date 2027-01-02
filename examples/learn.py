"""Train on whole games, select on validation games and audit a frozen candidate.

Only the research process requires NumPy. No training data enters the web bundle.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import log
from pathlib import Path

import numpy as np

from examples.arena import BASE, gather
from momokuri.ballot import VILLAGE
from momokuri.learning import PAIR, PUBLIC, SCHEMA, candidates
from momokuri.outcome import evaluate
from momokuri.roles import Role, validate_roster
from momokuri.record import _checksum


def load(folder, start, count):
    games = []
    for n in range(4*count):
        v, seed = "ABCF"[n%4], start+n
        d = json.loads((folder/f"{v}-{seed}.json").read_text())
        if (d["schema"], d["version"], d["variant"], d["seed"], d["samples"]) != (SCHEMA,BASE,v,seed,1):
            raise ValueError("wrong dataset or simulation version")
        record = d["record"]
        expected = dict(seed=seed, variant=v, human=None, requested=None, samples=1)
        if v == "F":
            expected["history"] = []
        if (record["format"] != BASE or record["setup"] != expected
                or record["position"][1] != "ended"
                or record["checksum"] != _checksum({k:a for k,a in record.items() if k!="checksum"})):
            raise ValueError("wrong or incomplete game journal")
        validate_roster(v, tuple(map(Role, d["roles"])))
        if not d["rounds"]:
            raise ValueError("missing first ballots")
        for day, turn in enumerate(d["rounds"],2):
            x, votes = turn["x"], turn["votes"]
            ids = x["ids"]
            if (x["day"] != day or ids != sorted(set(ids)) or not set(ids) <= set(range(10))
                    or not len(ids) == len(votes) == len(x["public"]) == len(x["pairs"])
                    or any(i==j or j not in ids for i,j in zip(ids,votes))
                    or np.shape(x["public"]) != (len(ids),len(PUBLIC))
                    or np.shape(x["pairs"]) != (len(ids),len(ids),len(PAIR))
                    or not all(np.isfinite(x[key]).all() for key in ("public","pairs"))):
                raise ValueError("invalid first-ballot sample")
        games.append(d)
    return games


def partitions(games, sizes):
    if len(games) != sum(sizes) or len({d["seed"] for d in games}) != len(games):
        raise ValueError("expected disjoint, complete deals")
    if min(sizes) <= 0 or any(n%4 for n in sizes):
        raise ValueError("use complete ABCF blocks")
    a,b,_ = sizes
    return games[:a],games[a:a+b],games[a+b:]


def payoffs(roles, ids, votes, voter):
    """Intervene on one vote only. No other sealed votes enter model inputs.
    Score +1/-1 on immediate personal win/loss, 0 if unresolved (including ties).
    Restricted to standard village incentives, never a full-game return.
    """
    tally = Counter(votes)
    tally[votes[voter]] -= 1
    rewards = []
    for target in ids:
        if target == ids[voter]:
            continue
        tally[target] += 1
        top, second = tally.most_common(2)
        terminal = (evaluate(roles, frozenset(ids)-{top[0]}) if top[1] > second[1] else None)
        rewards.append(0 if terminal is None else (1 if ids[voter] in terminal.winners else -1))
        tally[target] -= 1
    return rewards


def rows(games, task, eligible=VILLAGE):
    for k,game in enumerate(games):
        roles = tuple(map(Role, game["roles"]))
        for turn in game["rounds"]:
            x, votes = turn["x"], turn["votes"]
            ids = x["ids"]
            for i,actor in enumerate(ids):
                if task == "wolf":
                    p = x["public"][i][0]
                    # Structural zeros and certainties remain exact.
                    offset = log(max(p,1e-12)/max(1-p,1e-12))
                    yield k, [[0.]*len(PUBLIC), x["public"][i]], [0.,offset], int(roles[actor] == Role.WOLF), None, p
                    continue
                if task == "policy" and roles[actor] not in eligible:
                    continue
                js, vector = zip(*candidates(x,i))
                action = js.index(ids.index(votes[i]))
                if task == "vote":
                    yield k, vector, [r[0] for r in vector], action, None, None
                else:
                    yield k, vector, [0.]*len(vector), action, payoffs(roles, ids, votes, i), None


class Data:
    def __init__(self, games, task, eligible=VILLAGE):
        self.task = task
        self.n = len(games)
        data = list(rows(games,task,eligible))
        length = max(len(row[1]) for row in data)
        self.x = np.zeros((len(data),length,len(data[0][1][0])))
        self.base = np.full(self.x.shape[:2], -np.inf)
        self.reward = np.zeros_like(self.base)
        self.fixed = np.zeros(len(data),bool)
        for r,(_,vector,offset,_,gain,p) in enumerate(data):
            self.x[r,:len(vector)] = vector
            self.base[r,:len(offset)] = offset
            if gain is not None:
                self.reward[r,:len(gain)] = gain
            if p is not None and p in (0.,1.):
                self.fixed[r] = True
                self.base[r,int(1-p)] = -np.inf
        self.game = np.array([row[0] for row in data])
        self.action = np.array([row[3] for row in data])
        self.onehot = np.eye(length)[self.action]
        self.counts = np.bincount(self.game,minlength=self.n)
        if np.any(self.counts == 0):
            raise ValueError("no examples for a game")
        self.mass = 1/(self.n*self.counts[self.game])
        self.mask = np.isfinite(self.base)

    def scores(self, w):
        return self.base + np.einsum("ijk,k->ij",self.x,w)

    def prob(self, w):
        scores = self.scores(w)
        e = np.exp(scores-scores.max(axis=1,keepdims=True))
        return e/e.sum(axis=1,keepdims=True)

    def group(self, a):
        return np.bincount(self.game,weights=a,minlength=self.n)/self.counts

    def metric(self, w=None):
        if self.task == "policy":
            if w is None:
                rewards = self.onehot
            else:
                s = self.scores(w)
                # Uniform tie breaking; avoid dependence on seat numbering.
                best = s == s.max(axis=1,keepdims=True)
                rewards = best/best.sum(axis=1,keepdims=True)
            return {name:self.group((rewards*values).sum(axis=1)) for name,values in
                    [("utility", self.reward),("win_now",self.reward>0),("lose_now",self.reward<0)]}
        p = self.prob(np.zeros(self.x.shape[2]) if w is None else w)
        hit = p == p.max(axis=1,keepdims=True)
        return dict(brier=self.group(((p-self.onehot)**2).sum(axis=1)/(2 if self.task=="wolf" else 1)),
                    logloss=self.group(-np.log(np.maximum((p*self.onehot).sum(axis=1),1e-15))),
                    accuracy=self.group((hit*self.onehot).sum(axis=1)/hit.sum(axis=1)))


def fit(data, penalty, steps=100):
    """Full-batch Adam. Expected one-vote utility gradient uses all alternatives."""
    w = np.zeros(data.x.shape[2])
    first,second = w.copy(),w.copy()
    for n in range(1,steps+1):
        p = data.prob(w)
        if data.task == "policy":
            err = p*((p*data.reward).sum(axis=1,keepdims=True)-data.reward)
        else:
            err = p-data.onehot
        grad = np.einsum("ijk,ij,i->k",data.x,err,data.mass)+penalty*w
        first = .9*first+.1*grad
        second = .999*second+.001*grad**2
        w -= .025*(first/(1-.9**n))/(np.sqrt(second/(1-.999**n))+1e-8)
    return w


def means(metric):
    return {k:float(v.mean()) for k,v in metric.items()}


def interval(delta):
    # Resample independent games within each variant, never voters or days.
    blocks = delta.reshape(-1,4)
    gen = np.random.default_rng(760)
    picks = gen.integers(len(blocks), size=(4000,len(blocks),4))
    return np.quantile(blocks[picks,np.arange(4)].mean(axis=(1,2)),[.025,.975]).tolist()


def select(train, valid, task):
    dev = Data(valid,task)
    metric = "utility" if task == "policy" else "logloss"
    sign = -1 if task == "policy" else 1
    progress = []
    for n in sorted({4*max(1,len(train)*i//12) for i in (1,2,3)}):
        data = Data(train[:n],task)
        options = []
        for penalty in (.001,.01,.1):
            w = fit(data,penalty)
            score = means(dev.metric(w))
            options.append((sign*score[metric],penalty,w,score))
        best,penalty,weights,metrics = min(options,key=lambda item:item[0])
        progress.append(dict(games=n, penalty=penalty, validation=metrics,
                             weights=weights.tolist()))
    return dict(baseline=means(dev.metric()), steps=progress,
                chosen=min(range(len(progress)),key=lambda i:sign*progress[i]["validation"][metric]))


def audit(selected, test, task):
    chosen = selected["steps"][selected["chosen"]]
    data = Data(test,task)
    w = np.array(chosen["weights"])
    incumbent, challenger = data.metric(), data.metric(w)
    primary = "utility" if task=="policy" else "logloss"
    sign = 1 if task=="policy" else -1
    gain = sign*(challenger[primary]-incumbent[primary])
    ci = interval(gain)
    split = {v:dict(before=means({k:a[i::4] for k,a in incumbent.items()}),
                    after=means({k:a[i::4] for k,a in challenger.items()}))
             for i,v in enumerate("ABCF")}
    ok = ci[0] > 0 and sign*(chosen["validation"][primary]-selected["baseline"][primary]) > 0
    if task != "policy":
        ok = (ok and challenger["brier"].mean() < incumbent["brier"].mean()
              and all(s["after"][primary] < s["before"][primary] for s in split.values()))
    return dict(games=len(test), observations=len(data.action), before=means(incumbent),
                after=means(challenger), variants=split, metric=primary,
                improvement=float(gain.mean()), interval95=ci, passed=bool(ok))


def run(games, sizes):
    train,valid,test = partitions(games,sizes)
    tasks = ("vote","wolf","policy")
    # Freeze all candidates before consulting any of the test labels.
    selections = {t:select(train,valid,t) for t in tasks}
    from examples.league import compete
    league = compete(train,valid,test,Data,fit)
    results = {t:audit(selections[t],test,t) for t in tasks}
    return dict(schema=SCHEMA, opponent=BASE, public=PUBLIC, pair=PAIR, league=league,
                splits={key:[g["seed"] for g in split] for key,split in
                        zip(("train","validation","test"),(train,valid,test))},
                checksums=[g["record"]["checksum"] for g in games],
                selection=selections, test=results)


def frozen(report):
    """Only the pre-registered vote task can feed the live pressure model."""
    task = report["selection"]["vote"]
    chosen = task["steps"][task["chosen"]]
    weights = tuple(chosen["weights"])
    if len(weights) != len(PAIR)+len(PUBLIC) or not np.all(np.isfinite(weights)):
        raise ValueError("invalid coefficients")
    tag = sha256(json.dumps(report,sort_keys=True).encode()).hexdigest()[:12]
    return ('"""Frozen Phase 76 forecast. To update, use a new journal version."""\n'
            f'MODEL_ID = "{tag}"\nVOTE_ENABLED = {report["test"]["vote"]["passed"]}\n'
            f'VOTE_WEIGHTS = {weights!r}\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--start",type=int,default=760000)
    p.add_argument("--blocks",type=int,nargs=3,default=(12,4,6),metavar=("TRAIN","VALID","TEST"))
    p.add_argument("--reuse-only",action="store_true")
    args = p.parse_args()
    if min(args.blocks)<1 or args.start < 0 or args.start+4*sum(args.blocks)>2**32:
        p.error("expected disjoint positive blocks of legal seeds")
    if not args.reuse_only:
        gather(args.folder,args.start,sum(args.blocks),args.workers)
    result = run(load(args.folder,args.start,sum(args.blocks)),[4*n for n in args.blocks])
    (args.folder/"metrics.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    (args.folder/"candidate.py").write_text(frozen(result))
    for name,d in result["test"].items():
        print(name, d["observations"], d["before"], d["after"],d["interval95"],d["passed"])


if __name__ == "__main__":
    main()
