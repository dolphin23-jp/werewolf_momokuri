"""Play the Phase 34 observation schedule with the identical pre-game history."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path

from examples.discovery import audit
from momokuri.record import PHASE38, PHASE34, Record


def compare(old, new):
    original, trial = old["record"], new["record"]
    if (original["format"] != PHASE34 or trial["format"] != PHASE38
            or original["setup"] != trial["setup"] or old["roles"] != new["roles"]
            or any(a != {"type": "step"} for a in original["actions"] + trial["actions"])):
        raise ValueError("expected matched observation games")
    setup = trial["setup"]
    # Audit the public prefixes in the same version and with the same priors.
    checked, held = Record(**setup, version=PHASE38)._run(audit, new)
    rows = new["review"]["research"]["rows"]
    return dict(seed=setup["seed"], old=old["outcome"]["side"], new=new["outcome"]["side"],
                changed_nights=old["review"]["reports"] != new["review"]["reports"],
                checked=checked, held=held, considered=len(rows),
                adopted=sum(bool(r.get("adopted")) for r in rows),
                proven=sum(r["covered"] == r["population"] for r in rows))


def play(task):
    file, folder = task
    old = json.loads(file.read_text(encoding="utf-8"))
    setup = old["record"]["setup"]
    if setup["variant"] != "F" or setup["human"] is not None or old["roles"][0] != "fox":
        raise ValueError("expected a first-seat fox observation game")
    path = folder/file.name
    if path.exists():
        new = json.loads(path.read_text(encoding="utf-8"))
    else:
        match = Record(**setup, version=PHASE38)
        for _ in range(500):
            if match.session.game.outcome:
                break
            match.act({"type": "step"})
        new = dict(match.session.state(), record=match.export())
        if not new["outcome"]:
            raise RuntimeError("match did not finish")
        path.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    return compare(old, new)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    files = sorted(args.reference.glob("F*.json"))
    if not files:
        parser.error("provide the new/ folder of the Phase 34 experiment")
    args.folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(play, [(file, args.folder) for file in files]))
    with (args.folder/"matches.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
