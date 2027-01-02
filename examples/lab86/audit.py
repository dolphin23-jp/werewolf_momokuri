"""Audit paired interventions, optional full engine replay. Count pairs, not independent games."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from momokuri.record import Record, _checksum
from momokuri.events import Ballot
from .trial import N


def replay(job):
    r, day = job
    g = Record.restore(r["record"]).session.game
    b = next(e for e in g.view().events if isinstance(e, Ballot) and e.day == day)
    if (
        b.executed != r["executed"]
        or {str(i): v for i, v in b.votes} != r["votes"]
        or str(g.outcome.side) != r["side"]
    ):
        raise ValueError("replay mismatch")


def read_case(folder, case, index, mode):
    path = folder / f"{case['key']}-{index}-{mode}.json"
    result = json.loads(path.read_text())
    journal = result["record"]
    start = case["record"]
    prefix = start["actions"]
    target = case["compare"][index]
    if (
        _checksum({k: v for k, v in journal.items() if k != "checksum"}) != journal["checksum"]
        or journal["actions"][: len(prefix)] != prefix
        or journal["setup"] != start["setup"]
        or result["target"] != target
        or result["votes"]["1"] != target
        or set(result["votes"]) != set(map(str, case["alive"]))
        or result["kind"] != ("quiet", "declare", "argue", "neutral")[mode]
        or result["cost"]
        != (result["lines"][0]["minutes"] if mode == 2 else (0, 15, None, 15)[mode])
        or len(result["endings"]) != N
    ):
        raise ValueError(f"mismatched branch {path}")
    return result


def audit(queue, folder, workers=0):
    jobs = []
    metrics = {}
    for case in queue["cases"]:
        for i in range(2):
            arms = [read_case(folder, case, i, m) if m != 2 or i == 0 else None for m in range(4)]
            jobs.extend((a, case["day"]) for a in arms if a)
            for before, after in ((3, 1), (0, 3), (0, 1), (0, 2)):
                a, b = arms[before], arms[after]
                if not b:
                    continue
                label = a["kind"] + "_vs_" + b["kind"]
                n = sum(t != b["votes"][j] for j, t in a["votes"].items() if j != "1")
                counts = dict(
                    pairs=1,
                    any_change=int(n > 0),
                    changed_votes=n,
                    changed_execution_or_tie=int(a["executed"] != b["executed"]),
                    changed_winner_or_draw=int(a["side"] != b["side"]),
                )
                if after == 1:
                    target = b["target"]
                    before_ai = sum(t == target for j, t in a["votes"].items() if j != "1")
                    after_ai = sum(t == target for j, t in b["votes"].items() if j != "1")
                    counts.update(
                        before_on_target=before_ai,
                        after_on_target=after_ai,
                        net_toward=int(after_ai > before_ai),
                        net_away=int(after_ai < before_ai),
                        target_executed_before=int(a["executed"] == target),
                        target_executed_after=int(b["executed"] == target),
                    )
                for sample in ("all", case["sample"]):
                    metrics.setdefault(label, {}).setdefault(sample, Counter()).update(counts)
    if workers:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i, _ in enumerate(pool.map(replay, jobs), 1):
                if i % 8 == 0:
                    print("replayed", i, flush=True)
    return dict(
        queue=queue["id"],
        cases=len(queue["cases"]),
        branches=len(jobs),
        full_replays=len(jobs) if workers else 0,
        metrics=metrics,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("queue", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--replay", type=int, default=0, help="workers; 0 checks only metadata and checksums"
    )
    a = p.parse_args()
    stats = audit(json.loads(a.queue.read_text()), a.folder, a.replay)
    a.output.write_text(json.dumps(stats, indent=2) + "\n")
