"""Test a coevolution candidate in full games before promoting it.

The released policy is frozen. Scores are recommendations, never live patches.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path

from examples.discovery import SEEDS, audit, generate, read, survived
from momokuri._policy import CHALLENGER, CHAMPION, Pack, Policy, Village, policy
from momokuri.evolution import scenarios
from momokuri.record import PHASE33, PHASE30
from momokuri.session import Session
from momokuri.version import integrated

EXTRA = (*scenarios(10001, 16), 10207, 10381)


def evaluate(task):
    # A training candidate has no released journal format.
    seed, candidate = task
    previous = integrated.set(False)
    token = policy.set(candidate)
    try:
        session = Session("F", seed=seed, human=None, samples=4)
        for _ in range(500):
            session.act({"type": "step"})
            if session.game.outcome:
                break
        state = session.state()
        return dict(seed=seed, policy=asdict(candidate), roles=state["roles"],
                    eligible=survived(state), side=state["outcome"]["side"], events=state["events"])
    finally:
        integrated.reset(previous)
        policy.reset(token)


def compare(folder, seed, candidate):
    old, new = (read(folder / name, seed, version)
                for name, version in (("old", PHASE30), ("new", PHASE33)))
    other = json.loads((folder / "candidate" / f"F{seed}.json").read_text(encoding="utf-8"))
    if old["roles"] != new["roles"] or survived(old) != survived(new):
        raise ValueError(f"unmatched F{seed}")
    if ((other["roles"], other["eligible"], other["seed"]) != (new["roles"], survived(new), seed)
            or other["policy"] != asdict(candidate)):
        raise ValueError(f"unmatched candidate F{seed}, use a fresh experiment folder")
    row = dict(seed=seed, eligible=survived(new), old=old["outcome"]["side"],
               new=new["outcome"]["side"], candidate=other["side"])
    if row["eligible"]:
        review = new["review"]["endgame"]
        if review["policy"] != asdict(CHAMPION):
            raise ValueError("unmatched released policy")
        row["checked"], row["withheld"] = audit(new)
        row["depth"] = max((line["depth"] for line in review["lines"]), default=0)
        row["on_schedule"] = None
        if row["depth"]:
            ballots = [e for e in new["events"] if e["type"] == "ballot"]
            def completed(line):
                remaining = [e for e in ballots if e["day"] >= line["day"]]
                return (row["new"] == "village" and 0 < len(remaining) <= line["depth"]
                        and remaining[0]["executed"] == line["target"])
            row["on_schedule"] = all(completed(l) for l in review["lines"] if l["depth"])
        row["raids"] = sum(d["criterion"] == "counter_raid" for d in new["review"]["decisions"])
        covers = {}
        for event in new["events"]:
            if event.get("day") == 2 and event.get("claim") and new["roles"][event["actor"]] == "wolf":
                covers.setdefault(event["actor"], event["claim"]["role"])
        row["covers"] = sorted(covers.values())
    return row


def promote(rows, incumbent, candidate):
    """Only change one side in a paired test. Ties retain the incumbent."""
    if not rows:
        raise ValueError("no eligible comparison games")
    if incumbent.village != candidate.village and incumbent.pack != candidate.pack:
        raise ValueError("evaluate one side at a time against a fixed opponent")
    faction = "village" if incumbent.pack == candidate.pack else "wolves"

    def score(key):
        return sum(2*(r[key] == faction) + (r[key] == "draw") for r in rows)

    return candidate if score("candidate") > score("new") else incumbent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--training", type=Path, help="JSON from examples.evolve")
    parser.add_argument("--side", choices=("village", "wolves"), default="village")
    args = parser.parse_args()
    proposed = CHALLENGER
    if args.training:
        result = json.loads(args.training.read_text(encoding="utf-8"))["champion"]
        proposed = Policy(Village(**result["village"]), Pack(**result["pack"]))
    candidate = (Policy(proposed.village, CHAMPION.pack) if args.side == "village"
                 else Policy(CHAMPION.village, proposed.pack))
    path = args.folder / "candidate"
    path.mkdir(parents=True, exist_ok=True)
    seeds = SEEDS + EXTRA
    missing = [(s, candidate) for s in seeds if not (path / f"F{s}.json").exists()]
    with ProcessPoolExecutor(args.jobs) as pool:
        for item in pool.map(evaluate, missing):
            dest = path / f"F{item['seed']}.json"
            dest.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
            print(item["seed"], item["side"], flush=True)
    generate(args.folder, args.jobs, (("old", PHASE30), ("new", PHASE33)), seeds)
    rows = [compare(args.folder, s, candidate) for s in seeds]
    report = {"matches": rows, "released": asdict(CHAMPION), "candidate": asdict(candidate)}
    for group, selected in (("paired", SEEDS), ("extra", EXTRA)):
        subset = [r for r in rows if r["seed"] in selected and r["eligible"]]
        report[group] = {v: Counter(r[v] for r in subset) for v in ("old", "candidate", "new")}
        if group == "paired":
            report["recommended"] = asdict(promote(subset, CHAMPION, candidate))
        print(group, report[group])
    (args.folder / "report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
