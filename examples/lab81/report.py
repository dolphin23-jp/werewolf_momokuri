"""Offline 40-game report. Mask only the supplementary inputs, not the baseline."""
from argparse import ArgumentParser
import json
from pathlib import Path

from .transfer import restore
from momokuri.public_graph import encode
from momokuri.neural import predict, correct
from momokuri._model81 import MODEL
from momokuri._adapt81 import HEAD
from momokuri.roles import Role


def mask(x,group):
    n,e = x
    columns = {"report":(0,1,2,13,14), "vote":(8,9), "mention":(3,4,10,11)}
    return n,[[[0 if k in columns[group] else v for k,v in enumerate(row)] for row in actor] for actor in e]


def analyze(v,t,roles,ballot):
    x = encode(restore(v,t))
    raw = predict(x,MODEL)
    def adjusted(g):
        return correct(g,predict(g,MODEL),t["wolf"],t["vote"],HEAD)
    models = [t,raw,adjusted(x),*(adjusted(mask(x,k)) for k in ("report","vote","mention"))]
    seats = []
    for i in t["alive"]:
        j = ballot[i]
        seats.append(dict(i=i,truth=roles[i]==Role.WOLF,actual=j,
                          wolf=[round(m["wolf"][i],6) for m in models],
                          vote=[round(m["vote"][i][j],6) for m in models]))
    return dict(day=t["day"],seats=seats)


def render(folder,out):
    metrics = Path(__file__).resolve().parents[2]/"docs"/"phase81"
    d = json.loads((metrics/"adapt.json").read_text())
    if d["model"]!=MODEL["id"]:
        raise ValueError("model mismatch")
    games = []
    for i,scores in enumerate(d["games"]):
        v,s = "ABCF"[i%4],812000+i
        g = json.loads((folder/f"{v}-{s}-4.json").read_text())
        days = [analyze(v,t,g["roles"],dict(g["votes"][str(t["day"])])) for t in g["rounds"]]
        games.append(dict(variant=v,seed=s,days=days,scores=scores))
    payload = dict(games=games,results=d["results"])
    html = Path(__file__).with_suffix(".html").read_text()
    out.write_text(html.replace("/*DATA*/",json.dumps(payload,allow_nan=False).replace("<","\\u003c")))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("out",type=Path)
    a = p.parse_args()
    render(a.folder,a.out)
