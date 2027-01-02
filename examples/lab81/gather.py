"""Bounded, restartable collection. Each shard consists of complete ABCF blocks."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np

from .fast import simulate
from momokuri.public_graph import PAIRS, SCHEMA
from momokuri.roles import Role

SPLITS = ("train","valid","test")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def shard(task):
    path, start, count = task
    stamp = path.with_suffix(".json")
    if stamp.exists() and path.exists():
        info = json.loads(stamp.read_text())
        if info["checksum"] == digest(path) and (info["start"],info["count"]) == (start,count):
            return info,0
    rows = []
    outcomes = Counter()
    for j in range(count):
        seed = start+j
        samples, votes, roles, side = simulate("ABCF"[j%4],seed,(seed//4)%2)
        outcomes[side] += 1
        pair = PAIRS.index(tuple(i for i,r in enumerate(roles) if r==Role.WOLF))
        for (nodes,edges),actions in zip(samples,votes,strict=True):
            rows.append((nodes,edges,pair,[actions.get(i,-1) for i in range(10)],seed))
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as f:
        np.savez_compressed(f, **{k:np.asarray(a,dtype=d) for k,a,d in
            zip(("node","edge","pair","vote","seed"),zip(*rows),
                (np.uint16,np.uint16,np.int64,np.int64,np.int64),strict=True)})
    tmp.replace(path)
    info = dict(start=start,count=count,rows=len(rows),outcomes=outcomes,checksum=digest(path))
    stamp.write_text(json.dumps(info))
    return info,count


def gather(folder,start,sizes,chunk,workers):
    if (min(*sizes,chunk,workers)<1 or len(sizes)!=3 or any(n%8 for n in (*sizes,chunk))
            or start<0 or start+sum(sizes)>2**32):
        raise ValueError("positive multiples of eight games and distinct uint32 seeds required")
    folder.mkdir(exist_ok=True,parents=True)
    meta = dict(schema=SCHEMA,simulator="fast81.1",start=start,sizes=list(sizes),chunk=chunk)
    config = folder/"config.json"
    if config.exists() and json.loads(config.read_text())!=meta:
        raise ValueError("use a fresh output folder")
    config.write_text(json.dumps(meta))
    tasks = []
    for label,size in zip(SPLITS,sizes):
        for i in range(0,size,chunk):
            tasks.append((folder/f"{label}-{i:08d}.npz",start+i,min(chunk,size-i)))
        start += size
    t = time.perf_counter()
    done = new = 0
    files = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for (path,_,_), (info,n) in zip(tasks,pool.map(shard,tasks),strict=True):
            done += info["count"]
            new += n
            files[path.name] = info
            if len(files)%10==0 or done==sum(sizes):
                print(done,round(time.perf_counter()-t,2),"s",flush=True)
    meta.update(files=files)
    (folder/"manifest.json").write_text(json.dumps(meta,indent=2))
    return dict(workers=workers,new_games=new,seconds=time.perf_counter()-t,
                games=done,positions=sum(x["rows"] for x in files.values()))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--start",type=int,default=820000)
    p.add_argument("--sizes",type=int,nargs=3,default=[32000,4000,4000])
    p.add_argument("--chunk",type=int,default=400)
    a = p.parse_args()
    print(json.dumps(gather(a.folder,a.start,a.sizes,a.chunk,a.workers)))
