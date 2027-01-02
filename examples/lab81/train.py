"""Train a linear control and a relational network. Never select on test scores."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from momokuri.public_graph import PAIRS, NODES, EDGES, SCHEMA
from .gather import digest, SPLITS

W = 16
LEFT,RIGHT = torch.tensor(PAIRS).T
MEMBER = F.one_hot(torch.tensor(PAIRS),10).sum(1).float()
SELF = torch.eye(10,dtype=torch.bool)
BATCH = 256


class Model(nn.Module):
    """Directed messages, sum pooling, a pair decoder and a vote decoder.

    The control uses the same inputs and pooling but no hidden activations.
    """
    def __init__(self,linear=False):
        super().__init__()
        self.linear = linear
        self.sender = nn.Linear(len(NODES),W)
        self.receiver = nn.Linear(len(NODES),W,bias=False)
        self.relation = nn.Linear(len(EDGES),W,bias=False)
        self.reverse = nn.Linear(len(EDGES),W,bias=False)
        self.context = nn.Linear(len(NODES)+W,W)
        self.actor = nn.Linear(W,W)
        self.target = nn.Linear(W,W,bias=False)
        self.link = nn.Linear(W,W,bias=False)
        self.head = nn.Linear(W,2)

    def activate(self,x):
        return x if self.linear else x.relu()

    def forward(self,n,e):
        alive = n[:,:,0].bool()
        h = self.activate(self.sender(n)[:,:,None]+self.receiver(n)[:,None,:]
                          +self.relation(e)+self.reverse(e).transpose(1,2))
        z = self.activate(self.context(torch.cat((n,h.sum(2)/3),-1)))
        y = self.head(self.activate(self.actor(z)[:,:,None]+self.target(z)[:,None,:]+self.link(h)))
        pair = y[:,LEFT,RIGHT,0]+y[:,RIGHT,LEFT,0]
        pair = pair.masked_fill(~(alive[:,LEFT]|alive[:,RIGHT]),-1e8)
        vote = y[:,:,:,1].masked_fill(~alive[:,None,:]|SELF,-1e8)
        return pair,vote


def manifest(folder):
    data = json.loads((folder/"manifest.json").read_text())
    if data["schema"]!=SCHEMA or data["simulator"]!="fast81.1":
        raise ValueError("wrong schema or simulator")
    pos = data["start"]
    result = {}
    for group,size in zip(SPLITS,data["sizes"],strict=True):
        tasks = []
        for offset in range(0,size,data["chunk"]):
            name = f"{group}-{offset:08d}.npz"
            info = data["files"][name]
            count = min(data["chunk"],size-offset)
            if (info["start"]!=pos or info["count"]!=count or
                    digest(folder/name)!=info["checksum"]):
                raise ValueError("damaged or overlapping shard")
            tasks.append((folder/name,pos,count))
            pos += count
        result[group] = tasks
    return result


def read(task):
    path,start,count = task
    with np.load(path,allow_pickle=False) as d:
        seed, n, e, pair, vote = (torch.from_numpy(d[k].astype(np.int64 if k in
                                ("seed","pair","vote") else np.float32))
                                for k in ("seed","node","edge","pair","vote"))
    ids,ix,freq = seed.unique(return_inverse=True,return_counts=True)
    if not torch.equal(ids,torch.arange(start,start+count)):
        raise ValueError("missing or overlapping deals")
    alive = n[:,:,0].bool()
    if (not torch.equal(alive,vote>=0) or (vote==torch.arange(10)).any()
            or not alive.gather(1,vote.clamp_min(0))[alive].all()
            or not (alive*MEMBER[pair]).sum(1).bool().all()):
        raise ValueError("invalid labels")
    return n,e,pair,vote,1/freq[ix],seed


def batches(tasks,shuffle=None):
    order = list(tasks)
    if shuffle is not None:
        Random(shuffle).shuffle(order)
    for task in order:
        tensors = read(task)
        m = len(tensors[0])
        indices = torch.randperm(m) if shuffle is not None else torch.arange(m)
        for j in indices.split(BATCH):
            yield tuple(a.index_select(0,j) for a in tensors)


def losses(model,b):
    n,e,pair,vote,mass,seed = b
    p,q = model(n,e)
    a = F.cross_entropy(p,pair,reduction="none")
    v = F.cross_entropy(q.transpose(1,2),vote,ignore_index=-1,reduction="none")
    return a,v.sum(1)/(vote>=0).sum(1),p,q


@torch.no_grad()
def metrics(model,tasks):
    totals = torch.zeros(8,dtype=torch.float64)
    for b in batches(tasks):
        a,v,p,q = losses(model,b)
        n,e,pair,vote,mass,_ = b
        alive = vote>=0
        w = (p.softmax(-1)@MEMBER).clamp(1e-7,1-1e-7)
        true = MEMBER[pair]
        bw = (w-true)**2
        lw = F.binary_cross_entropy(w,true,reduction="none")
        bv = ((q.softmax(-1)-F.one_hot(vote.clamp_min(0),10))**2).sum(-1)
        def avg(x):
            return (x*alive).sum(1)/alive.sum(1)
        results = [a,v,avg(lw),avg(bw),avg(bv),(p.argmax(1)==pair).float(),avg(q.argmax(-1)==vote)]
        totals += torch.stack([*(mass*r for r in results),mass]).sum(1).double()
    return dict(zip(("pair_loss","vote_loss","wolf_loss","wolf_brier","vote_brier","pair_hit","vote_hit"),
                    (totals[:-1]/totals[-1]).tolist()))


def fit(tasks,linear,epochs,seed):
    torch.manual_seed(seed)
    model = Model(linear)
    opt = torch.optim.AdamW(model.parameters(),lr=.003)
    best,history = float("inf"),[]
    for epoch in range(1,epochs+1):
        for b in batches(tasks["train"],seed+epoch):
            a,v,*_ = losses(model,b)
            opt.zero_grad(set_to_none=True)
            loss = ((a+v)*b[4]).sum()/b[4].sum()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(),3.)
            opt.step()
        score = metrics(model,tasks["valid"])
        history.append(score)
        value = score["pair_loss"]+score["vote_loss"]
        print("linear" if linear else "graph",epoch,round(value,5),flush=True)
        if value<best:
            best,chosen = value,epoch
            weights = {k:t.detach().clone() for k,t in model.state_dict().items()}
    model.load_state_dict(weights)
    return model,dict(chosen=chosen,validation=history)


def train(folder,out,epochs,seed):
    start = time.perf_counter()
    tasks = manifest(folder)
    out.mkdir(exist_ok=True,parents=True)
    result = dict(schema=SCHEMA,seed=seed,epochs=epochs,torch=torch.__version__,
                  manifest=digest(folder/"manifest.json"))
    models = {}
    for key in ("linear","graph"):
        model,result[key] = fit(tasks,key=="linear",epochs,seed)
        models[key] = model
        weights = {k:t.tolist() for k,t in model.state_dict().items()}
        raw = json.dumps(weights,allow_nan=False,separators=(",",":"))
        result[key]["id"] = sha256(raw.encode()).hexdigest()[:12]
        (out/f"{key}.json").write_text(raw)
    for k,m in models.items():
        result[k]["test"] = metrics(m,tasks["test"])
        print(k,result[k]["test"],flush=True)
    result["seconds"] = time.perf_counter()-start
    (out/"training.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--epochs",type=int,default=8)
    p.add_argument("--seed",type=int,default=810)
    args = p.parse_args()
    if args.epochs<=0:
        p.error("positive epochs required")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    train(args.folder,args.out,args.epochs,args.seed)
