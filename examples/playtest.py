"""Reproducible observation matches using the same journal as the browser."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from momokuri.record import FORMAT, PHASE38, PHASE34, PHASE33, PHASE30, PHASE29, PHASE21, PREVIOUS, Record


def run(task):
    folder, variant, seed, version = task
    record = Record(variant=variant, seed=seed, human=None, samples=4, version=version)
    for _ in range(500):
        if record.session.game.outcome:
            break
        record.act({"type": "step"})
    state = record.session.state()
    if not state["outcome"]:
        raise RuntimeError(f"{variant}{seed} did not finish")
    state["record"] = record.export()
    name = f"{variant}{seed}"
    path = folder / (name + ".json")
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)
    return name, state["outcome"]["side"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seed", type=int, default=2101)
    parser.add_argument("--games", type=int, default=16, help="matches per variant")
    parser.add_argument("--jobs", type=int, default=2)
    rules = parser.add_mutually_exclusive_group()
    rules.add_argument("--phase38", action="store_true", help="replay with the Phase 38 rules")
    rules.add_argument("--phase34", action="store_true", help="replay with the Phase 34 rules")
    rules.add_argument("--phase33", action="store_true", help="replay with the Phase 33 rules")
    rules.add_argument("--phase30", action="store_true", help="replay with the Phase 30 rules")
    rules.add_argument("--phase29", action="store_true", help="replay with the Phase 29 rules")
    rules.add_argument("--phase21", action="store_true", help="replay with the Phase 21 rules")
    rules.add_argument("--phase15", action="store_true", help="replay with the Phase 15 rules")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    if args.games < 1 or args.jobs < 1 or not 0 <= args.seed <= 2**32 - args.games:
        parser.error("use positive game and worker counts and a valid seed range")
    version = (PREVIOUS if args.phase15 else PHASE21 if args.phase21 else
               PHASE29 if args.phase29 else PHASE30 if args.phase30 else
               PHASE33 if args.phase33 else PHASE34 if args.phase34 else
               PHASE38 if args.phase38 else FORMAT)
    tasks = [(args.folder, v, seed, version) for seed in range(args.seed, args.seed + args.games)
             for v in "ABCF"]
    if any((args.folder / f"{v}{seed}.json").exists() for _, v, seed, _ in tasks):
        parser.error("use a new folder or a different seed range")
    with ProcessPoolExecutor(args.jobs) as pool:
        for name, side in pool.map(run, tasks):
            print(name, side, flush=True)


if __name__ == "__main__":
    main()
