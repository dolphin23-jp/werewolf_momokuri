"""Reproduce Phase 81 in a dedicated lab folder. Never patch browser policy files."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


def run(root, workers, evaluate_only):
    if workers < 1:
        raise ValueError("at least one worker required")
    root.mkdir(exist_ok=True,parents=True)
    fast,ref,models = (root/name for name in ("fast","reference","models"))

    def step(action,*args):
        print("Phase 81",action,flush=True)
        subprocess.run([sys.executable,"-m",f"examples.lab81.{action}",*map(str,args)],
                       env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1"),
                       check=True)

    if not evaluate_only:
        step("gather",fast,"--workers",workers)
        step("train",fast,models)
        step("reference",ref,"--workers",workers)
        step("reference",ref,"--workers",workers,"--start",812000,"--blocks",10)
    step("export",fast,models)
    step("transfer",ref,models,fast)
    step("adapt",ref,models)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--evaluate-only",action="store_true",help="reuse Phase 81 shards, weights and reference games")
    a = p.parse_args()
    run(a.root,a.workers,a.evaluate_only)
