"""Dependency-free inference for postgame comparisons. No training in the client."""
from math import exp, fsum, log, tanh
try:
    from math import sumprod
except ImportError:  # Python 3.11
    def sumprod(a,b):
        return fsum(x*y for x,y in zip(a,b,strict=True))

from .public_graph import encode, PAIRS, SCHEMA


def softmax(scores):
    maximum = max(scores)
    vals = [exp(v-maximum) for v in scores]
    total = fsum(vals)
    return [x/total for x in vals]


def predict(graph, model):
    if model["schema"]!=SCHEMA:
        raise ValueError("wrong public schema")
    nodes, edges = graph
    limits = model["limits"]
    w = model["weights"]

    def cap(row,field):
        return [min(a,b) for a,b in zip(row,limits[field],strict=True)]

    def project(layer,x):
        bias = w.get(layer+".bias")
        if bias is None:
            return [sumprod(row,x) for row in w[layer+".weight"]]
        return [sumprod(row,x)+b for row,b in zip(w[layer+".weight"],bias,strict=True)]

    def combine(*vectors):
        s = [sum(parts) for parts in zip(*vectors,strict=True)]
        return s if model["linear"] else [max(0.,x) for x in s]

    n = [cap(x,"node") for x in nodes]
    sender = [project("sender",x) for x in n]
    receiver = [project("receiver",x) for x in n]
    ten = range(10)
    h = []
    for i in ten:
        row = []
        for j in ten:
            rel = project("relation",cap(edges[i][j],"edge"))
            rev = project("reverse",cap(edges[j][i],"edge"))
            row.append(combine(sender[i],receiver[j],rel,rev))
        h.append(row)
    z = [combine(project("context",n[i]+[sum(v)/3 for v in zip(*h[i])])) for i in ten]
    actor = [project("actor",x) for x in z]
    target = [project("target",x) for x in z]
    hidden = [[combine(actor[i],target[j],project("link",h[i][j]))
               for j in ten] for i in ten]
    y = [[project("head",row) for row in rows] for rows in hidden]
    pair = softmax([y[i][j][0]+y[j][i][0] if n[i][0] or n[j][0] else -float("inf")
                    for i,j in PAIRS])
    wolf = [fsum(p for p,ij in zip(pair,PAIRS) if i in ij) for i in ten]
    vote = [softmax([y[i][j][1] if n[j][0] and i!=j else -float("inf") for j in ten])
            for i in ten]
    return dict(wolf=wolf,vote=vote,pair=pair,hidden=hidden,context=z)


def logit(p):
    return log(max(1e-12,p)/max(1e-12,1-p))


def inputs(graph,net,base_wolf,base_vote,deep):
    """Features for the transfer layer. No parameters depend on a seat index."""
    n,e = graph
    wolf = []
    vote = []
    for i in range(10):
        w = [1.,base_wolf[i],tanh(logit(base_wolf[i])/4),*n[i],
             *(sum(row[k] for row in e[i]) for k in range(len(e[i][0]))),
             *(sum(row[i][k] for row in e) for k in range(len(e[i][0])))]
        if deep:
            w.extend([net["wolf"][i],*(tanh(v) for v in net["context"][i])])
        wolf.append(w)
        actions = []
        for j in range(10):
            x = [base_vote[i][j],log(max(1e-8,base_vote[i][j]))/4,base_wolf[j],
                 *n[j],*e[i][j],*e[j][i]]
            if deep:
                x.extend([net["wolf"][j],net["vote"][i][j],
                          *(tanh(v) for v in net["hidden"][i][j])])
            actions.append(x)
        vote.append(actions)
    return wolf,vote


def correct(graph,net,base_wolf,base_vote,head):
    """Learned residual on public probabilities. Keep impossible events masked."""
    w,v = inputs(graph,net,base_wolf,base_vote,head["deep"])
    wolf = [p if p<=0 or p>=1 else softmax([0.,logit(p)+sumprod(row,head["wolf"])])[1]
            for row,p in zip(w,base_wolf)]
    vote = [softmax([log(p)+sumprod(row,head["vote"]) if p>0 else -float("inf")
                     for row,p in zip(rows,prior)]) if any(prior) else [0.]*10
            for rows,prior in zip(v,base_vote)]
    return dict(wolf=wolf,vote=vote)


def observe(public, incumbent, baseline, human):
    """Freeze both models before the referee requests or opens any AI ballot."""
    from ._model81 import MODEL
    from ._adapt81 import HEAD
    graph = encode(public)
    result = predict(graph,MODEL)
    votes = [incumbent.observer(i).votes if i in public.alive else [0.]*10 for i in range(10)]
    adjusted = correct(graph,result,baseline,votes,HEAD)
    return dict(day=public.day, alive=sorted(public.alive),
                wolf=baseline, neural=result["wolf"], adjusted=adjusted["wolf"],
                votes=[dict(actor=i, base=votes[i], net=result["vote"][i], fit=adjusted["vote"][i])
                       for i in sorted(public.alive) if i!=human])


def review(saved,events,roles):
    from ._model81 import MODEL
    from .events import Ballot
    from .roles import Role
    answers = {b.day:dict(b.votes) for b in events if isinstance(b,Ballot) and b.round==1}
    days = []
    for turn in saved:
        ids = turn["alive"]
        truth = [int(r==Role.WOLF) for r in roles]
        scores = [fsum((turn[k][i]-truth[i])**2 for i in ids)/len(ids) for k in ("wolf","neural","adjusted")]
        rows = []
        for v in turn["votes"]:
            actual = answers[turn["day"]][v["actor"]]
            rows.append(dict(actor=v["actor"],actual=actual,base=v["base"][actual],
                             net=v["net"][actual],fit=v["fit"][actual],top=v["fit"].index(max(v["fit"]))))
        days.append(dict(day=turn["day"],scores=scores,votes=rows,
                         seats=[dict(i=i,base=turn["wolf"][i],net=turn["neural"][i],fit=turn["adjusted"][i],
                                     actual=truth[i]) for i in ids]))
    return dict(model=MODEL["id"],days=days)
