"""Inspect the protocol search or reproduce the paired Phase 29/30 trial."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
import json
from pathlib import Path

from examples.playtest import run
from momokuri import Game, Role
from momokuri._policy import CHAMPION, policy
from momokuri._council import _worlds
from momokuri.claims import records
from momokuri.discovery import opening_search
from momokuri.events import Ballot, Claim, Dawn, Phase, Speech
from momokuri.record import PHASE30, PHASE29


# Fixed before comparing results. Keep first-night curses in the audit trail.
SEEDS = (7203, 7207, 7218, 7230, 7233, 7238, 7261, 9006, 9008, 9018, 9030, 9039,
         9044, 9049, 9054, 9057, 9079, 9085, 9092, 9127, 9133, 9146, 9147)
VERSIONS = (("old", PHASE29), ("new", PHASE30))


def read(folder, seed, version):
    state = json.loads((folder / f"F{seed}.json").read_text(encoding="utf-8"))
    journal = state["record"]
    if (journal["format"] != version or journal["setup"] != dict(
            variant="F", seed=seed, human=None, samples=4, requested=None)
            or not state["outcome"] or state["roles"][0] != "fox"
            or any(a != {"type": "step"} for a in journal["actions"])):
        raise ValueError(f"unexpected observation match in {folder} for F{seed}")
    return state


def survived(state):
    return 0 not in next(e["missing"] for e in state["events"] if e["type"] == "dawn")


def audit(state):
    """Rebuild public prefixes first. Only compare with the deal after inference."""
    public = Game("F", seed=0).view()
    events = []
    alive = public.alive
    checked = withheld = 0
    for e in state["events"]:
        if e["type"] == "dawn":
            alive -= set(e["missing"])
            events.append(Dawn(e["day"], tuple(e["missing"]), e["revived"]))
        elif claim := e.get("claim"):
            statement = Claim(**dict(claim, role=Role(claim["role"])))
            events.append(Speech(e["day"], e["actor"], "", e["minutes"], statement))
        elif e["type"] == "ballot":
            before = replace(public, day=e["day"], phase=Phase.VOTING,
                             alive=alive, events=tuple(events))
            token = policy.set(None if state["record"]["format"] == PHASE30 else CHAMPION)
            try:
                worlds = _worlds(before)
            finally:
                policy.reset(token)
            if not worlds and not set(range(1, 10)) <= records(events).keys():
                withheld += 1
            elif tuple(map(Role, state["roles"])) not in worlds:
                raise ValueError(f"true deal excluded before day {e['day']} ballot")
            else:
                checked += 1
            events.append(Ballot(e["day"], e["round"], tuple(map(tuple, e["votes"])), e["executed"]))
            alive -= {e["executed"]}
    return checked, withheld


def observe(new, seed):
    enabled = survived(new)
    if bool(new["review"].get("search")) != enabled:
        raise ValueError(f"unexpected protocol activation in F{seed}")
    row = dict(seed=seed, eligible=enabled, new=new["outcome"]["side"])
    if enabled:
        row["checked"], row["withheld"] = audit(new)
        day = [e for e in new["events"] if e.get("day") == 2]
        claims = {}
        for event in day:
            claim = event.get("claim")
            if claim and event["actor"]:
                if claim["retract"]:
                    claims.pop(event["actor"], None)
                else:
                    claims[event["actor"]] = claim["role"]
        executed = next((e["executed"] for e in day if e["type"] == "ballot"
                         and e["executed"] is not None), None)
        night = next((n for n in new["review"]["reports"] if n["night"] == 2), {})
        guards = dict(night.get("guards", []))
        row.update(claims=len(claims), hunters=list(claims.values()).count("hunter"),
                   executed=new["roles"][executed] if executed is not None else None,
                   mutual=any(guards.get(t) == i for i, t in guards.items()),
                   tested=any(t == 0 for _, t in night.get("divinations", [])))
    return row


def generate(folder, workers, versions, seeds):
    tasks = []
    for name, version in versions:
        path = folder / name
        path.mkdir(exist_ok=True, parents=True)
        for seed in seeds:
            if not (path / f"F{seed}.json").exists():
                tasks.append((path, "F", seed, version))
    if tasks:
        with ProcessPoolExecutor(workers) as pool:
            for name, side in pool.map(run, tasks):
                print(name, side, flush=True)


def trial(folder, workers):
    generate(folder, workers, VERSIONS, SEEDS)
    rows = []
    for seed in SEEDS:
        old, new = (read(folder / name, seed, version) for name, version in VERSIONS)
        if old["roles"] != new["roles"] or survived(old) != survived(new):
            raise ValueError(f"unmatched openings in F{seed}")
        rows.append(dict(old=old["outcome"]["side"], **observe(new, seed)))
    eligible = [r for r in rows if r["eligible"]]
    return dict(eligible=len(eligible), excluded=len(rows)-len(eligible),
                wins={key: Counter(r[key] for r in eligible) for key, _ in VERSIONS},
                matches=rows)


def stress(folder, workers):
    # This filter selects scenarios for testing only. The policy sees a public dawn.
    seeds = [s for s in range(10001, 10401) if Game("F", seed=s).roles[0] == Role.FOX]
    generate(folder, workers, (("stress", PHASE30),), seeds)
    rows = [observe(read(folder / "stress", seed, PHASE30), seed) for seed in seeds]
    eligible = [r for r in rows if r["eligible"]]
    return dict(eligible=len(eligible), excluded=len(rows)-len(eligible),
                wins=Counter(r["new"] for r in eligible), matches=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matches", type=Path, help="run or reuse paired journals here")
    parser.add_argument("--stress", type=Path, help="test the new AI on a separate seed range")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--json", type=Path, help="write all responses and any trial results")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("worker count must be positive")
    report = {"protocols": []}
    print("最大狼組数  最低村確定人数  騙り配分数  申告する役職の組分け")
    for plan in opening_search():
        print(f"{plan.worst_pairs:10}  {plan.guaranteed_clear:14}  {len(plan.responses):10}  {plan.label}")
        report["protocols"].append(dict(label=plan.label, worst_pairs=plan.worst_pairs,
                                        guaranteed_clear=plan.guaranteed_clear, **asdict(plan)))
    if args.matches:
        data = trial(args.matches, args.jobs)
        report["trial"] = data
        print(f"対象 {data['eligible']}局、除外 {data['excluded']}局")
        for key, version in VERSIONS:
            print(version, dict(data["wins"][key]))
    if args.stress:
        data = stress(args.stress, args.jobs)
        report["stress"] = data
        print(f"追加対象 {data['eligible']}局、除外 {data['excluded']}局", dict(data["wins"]))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
