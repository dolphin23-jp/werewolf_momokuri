"""Build an offline audit viewer from the released model and sealed evaluation set."""
import argparse
import json
from pathlib import Path
from examples.learn import load, frozen
from momokuri.learning import vote_distribution
from momokuri._model76 import VOTE_WEIGHTS


def render(folder):
    root = Path(__file__).resolve().parents[1]
    m = json.loads((root/"docs/metrics76.json").read_text())
    if frozen(m) != (root/"momokuri/_model76.py").read_text():
        raise ValueError("forecast and report mismatch")
    seeds = m["splits"]["test"]
    games = load(folder,seeds[0],len(seeds)//4)
    if [g["record"]["checksum"] for g in games]!=m["checksums"][-len(seeds):]:
        raise ValueError("different game journals")
    rows = []
    for g in games:
        for turn in g["rounds"]:
            x = turn["x"]
            for i,a in enumerate(x["ids"]):
                rows.append([g["variant"],g["seed"],x["day"],a,turn["votes"][i],
                             [[j,pair[1],p] for j,pair,p in zip(x["ids"],x["pairs"][i],
                             vote_distribution(x,i,VOTE_WEIGHTS)) if j!=a]])
    data = dict(rows=rows, test=m["test"], transfer=json.loads((root/"docs/transfer76.json").read_text()))
    template = Path(__file__).with_suffix(".html").read_text()
    return template.replace("/*DATA*/",json.dumps(data,allow_nan=False).replace("<","\\u003c"))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    args.output.write_text(render(args.folder))
