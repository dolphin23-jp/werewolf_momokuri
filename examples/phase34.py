"""Compare four learning conditions on identical deals in chronological order."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from examples.discovery import audit
from momokuri.adaptation import REFERENCE, Trends, WINDOW, observe, summarize, trends, validate
from momokuri.evolution import scenarios
from momokuri.record import PHASE34, PHASE33, Record
from momokuri.session import Session
from momokuri.version import integrated

ARMS = ("old", "village", "pack", "new")


def check_reference(folder):
    """Independently reconstruct the initial statistics from finished Phase 33 games."""
    samples = []
    for file in sorted(folder.glob("F*.json")):
        state = json.loads(file.read_text(encoding="utf-8"))
        if state["record"]["format"] != PHASE33:
            raise ValueError("expected a Phase 33 report")
        sample = observe(state)
        if sample is not None:
            samples.append(sample)
    if summarize(samples) != REFERENCE:
        raise ValueError("reference statistics do not match")
    print(f"verified {len(samples)} reference games")


def play(seed, arm, rows):
    if arm in ("old", "new"):
        r = Record(variant="F", seed=seed, human=None, samples=4,
                   version=PHASE33 if arm == "old" else PHASE34,
                   history=rows if arm == "new" else None)
        for _ in range(500):
            if r.session.game.outcome:
                break
            r.act({"type": "step"})
        return dict(r.session.state(), record=r.export())
    model = Trends(validate(rows), adapt_pack=arm == "pack", adapt_village=arm == "village")
    previous = integrated.set(False)
    token = trends.set(model)
    try:
        s = Session("F", seed=seed, human=None, samples=4)
        for _ in range(500):
            if s.game.outcome:
                break
            s.act({"type": "step"})
        return dict(s.state(), experiment=dict(seed=seed, arm=arm, history=rows))
    finally:
        integrated.reset(previous)
        trends.reset(token)


def series(task):
    folder, arm, seeds = task
    path = folder / arm
    path.mkdir(exist_ok=True, parents=True)
    rows, results = [], []
    for seed in seeds:
        dest = path / f"F{seed}.json"
        if dest.exists():
            state = json.loads(dest.read_text(encoding="utf-8"))
        else:
            state = play(seed, arm, rows)
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            tmp.replace(dest)
        if arm in ("old", "new"):
            journal = state["record"]
            setup = dict(variant="F", human=None, seed=seed, requested=None, samples=4)
            if arm == "new":
                setup["history"] = rows
            ok = (journal["format"] == (PHASE33 if arm == "old" else PHASE34)
                  and journal["setup"] == setup and all(a == {"type": "step"} for a in journal["actions"]))
        else:
            ok = state["experiment"] == dict(seed=seed, arm=arm, history=rows)
        if not ok or not state["outcome"]:
            raise ValueError(f"invalid trial file {dest}")
        sample = observe(state)
        checked = withheld = 0
        if sample and arm == "new":
            token = trends.set(Trends(validate(rows)))
            try:
                checked, withheld = audit(state)
            finally:
                trends.reset(token)
        if sample and arm != "old":
            rows = (rows + [list(sample)])[-WINDOW:]
        lines = state["review"].get("endgame", {}).get("lines", [])
        results.append(dict(seed=seed, roles=state["roles"], sample=sample,
                            checked=checked, withheld=withheld,
                            first=lines[0]["target"] if lines else None,
                            depth=max((l["depth"] for l in lines), default=0),
                            outcome=state["outcome"]["side"]))
        print(arm, seed, sample, flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seed", type=int, default=44001)
    parser.add_argument("--games", type=int, default=24)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--reference", type=Path, help="verify the original Phase 33 new/ folder")
    args = parser.parse_args()
    if args.reference:
        check_reference(args.reference)
    if args.games < 1:
        parser.error("positive game count required")
    seeds = scenarios(args.seed, args.games)
    with ProcessPoolExecutor(args.jobs) as pool:
        data = dict(zip(ARMS, pool.map(series, [(args.folder, a, seeds) for a in ARMS])))
    for group in zip(*data.values()):
        if any((g["roles"], bool(g["sample"])) != (group[0]["roles"], bool(group[0]["sample"]))
               for g in group):
            raise ValueError("unmatched games")
    stats = {}
    for k, matches in data.items():
        rows = [m["sample"] for m in matches if m["sample"]]
        stats[k] = dict(wins=Counter(r[-1] for r in rows),
                        covers=Counter("/".join(r[:2]) for r in rows))
        print(k, stats[k])
    (args.folder / "report.json").write_text(json.dumps(dict(stats=stats, matches=data),
                                                        indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
