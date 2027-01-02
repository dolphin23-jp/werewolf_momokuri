"""Precompute playable comparisons for the blind queue."""

from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
from pathlib import Path
import json
from momokuri.record import Record
from .trial import play, complete


def one(task):
    folder, case, mode = task
    key = case["key"]
    root = None
    for i, target in enumerate(case["compare"]):
        kind = ("quiet", "declare", "argue", "neutral")[mode]
        if mode == 2 and i:
            continue
        index = 0 if mode == 2 else None
        path = folder / f"{key}-{i}-{mode}.json"
        if path.exists():
            continue
        if root is None:
            root = Record.restore(case["record"])
        r, out = play(root, target, kind, index=index)
        out.update(complete(r))
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False))
        tmp.replace(path)
    return key, mode


def run(queue, folder, workers):
    folder.mkdir(exist_ok=True, parents=True)
    tasks = [(folder, d, m) for d in queue["cases"] for m in (0, 1, 2, 3)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, f in enumerate(as_completed(pool.submit(one, t) for t in tasks), 1):
            print(i, *f.result(), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("queue", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    run(json.loads(a.queue.read_text()), a.folder, a.workers)
