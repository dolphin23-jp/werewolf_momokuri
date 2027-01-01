"""Compare matched first ballots and public forecasts from completed observation games."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from momokuri.events import Ballot, Phase
from momokuri.perspective import perspective
from momokuri.positions import positions, pledge
from momokuri.record import PHASE40, PHASE38, Record
from momokuri.version import audited, coordinated, integrated


def play(task):
    """Predict twice on the identical *raw* public prefix, before opening any votes."""
    folder, variant, seed, version = task
    record = Record(variant=variant, seed=seed, human=None, version=version)
    game = record.session.game
    metrics = Counter()
    for _ in range(500):
        if game.outcome:
            break
        opening = game.phase is Phase.VOTING and game.round == 1
        if opening:
            snapshot = game.view()
            calls = record._run(positions, snapshot.events, snapshot.day)
            boards = {}
            for flag in (False, True):
                token = integrated.set(flag)
                revision = audited.set(False)
                coordination = coordinated.set(False)
                try:
                    boards[flag] = perspective(snapshot)
                finally:
                    integrated.reset(token)
                    audited.reset(revision)
                    coordinated.reset(coordination)
        record.act({"type": "step"})
        if opening:
            ballot = game.view().events[-1]
            if not isinstance(ballot, Ballot):
                raise ValueError("missing ballot")
            for voter, target in ballot.votes:
                call = calls.get(voter)
                if call and pledge(call):
                    metrics["public_pledges"] += 1
                    metrics["pledge_changes"] += call.nomination != target
                for flag, key in ((False, "prior_model"), (True, "current_model")):
                    row = boards[flag].observer(voter)
                    metrics[key] += sum((p - (i == target))**2 for i, p in enumerate(row.votes))
    if not game.outcome:
        raise RuntimeError("game did not finish")
    saved = dict(record.session.state(), record=record.export(), forecasts=metrics)
    (folder/f"{variant}{seed}.json").write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")


def inspect(state):
    # The report can be checked against a restored journal. This routine
    # consumes finished simulations, never passes the revealed deal to an AI.
    decisions = state["review"]["decisions"]
    votes = {(d["day"], d["actor"]): d for d in decisions
             if d["kind"] == "vote" and d["round"] == 1}
    totals = Counter(games=1, decisions=len(votes))
    totals.update(state.get("forecasts", {}))
    for e in state["events"]:
        if e["type"] != "ballot" or e["round"] != 1:
            continue
        day, cast = e["day"], dict(e["votes"])
        for actor, target in cast.items():
            decision = votes[day, actor]
            if target != decision["target"]:
                raise ValueError("committed action disagrees with decision")
            proposal = decision["memory"]["proposal"]
            if proposal is not None:
                totals["mentions"] += 1
                totals["different"] += int(proposal != target)
            readings = decision.get("social")
            if readings:
                totals["pledges"] += int(readings["pledged"])
                totals["changed"] += int(readings["pledged"] and proposal != target)
                for row in readings["others"]:
                    totals["directions"] += 1
                    for axis, score in row["trust"].items():
                        if axis != "evidence" and score is not None:
                            totals[axis] += 1
            # Each predicted recipient logs the public forecast *from* every
            # other voter, including those not expected to choose that seat.
            for item in decision["perspective"]["observers"]:
                actual = int(cast[item["seat"]] == actor)
                totals["squared_error"] += (item["vote"]-actual)**2
            totals["uniform_error"] += 1-1/(len(cast)-1)
            totals["adjusted"] += any(a["code"] == "social" for a in decision["adjustments"])
    totals["night_agreements"] = sum(d["criterion"] == "agreement" for d in decisions)
    totals["overrides"] = sum(d["preferred"] != d["target"] for d in decisions)
    return totals


def summarize(folder):
    rows = []
    totals = {"old": Counter(), "new": Counter()}
    paths = sorted((folder/"old").glob("*.json"))
    if not paths or {f.name for f in paths} != {f.name for f in (folder/"new").glob("*.json")}:
        raise ValueError("two complete matched folders required")
    for path in paths:
        pair = {}
        for arm, version in (("old", PHASE38), ("new", PHASE40)):
            game = json.loads((folder/arm/path.name).read_text(encoding="utf-8"))
            record = game["record"]
            if (not game["outcome"] or record["format"] != version or record["setup"]["human"] is not None
                    or any(a != {"type": "step"} for a in record["actions"])):
                raise ValueError("expected completed observation games")
            if arm == "old":
                setup, roles = record["setup"], game["roles"]
            if record["setup"] != setup or roles != game["roles"]:
                raise ValueError("paired games require identical deals and setup")
            metrics = inspect(game)
            totals[arm].update(metrics)
            pair[arm] = dict(metrics, side=game["outcome"]["side"])
        rows.append(dict(game=path.stem, **pair))
    for counts in totals.values():
        for key in ("prior_model", "current_model"):
            if key in counts:
                counts[key+"_per_vote"] = round(counts[key]/counts["decisions"], 5)
        for key in ("squared_error", "uniform_error"):
            counts[key.replace("error", "per_vote")] = round(counts[key]/counts["decisions"], 5)
    return dict(totals=totals, games=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--play", action="store_true", help="generate the 24 observation matches")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    if args.play:
        tasks = []
        for arm, version in (("old", PHASE38), ("new", PHASE40)):
            dest = args.folder/arm
            dest.mkdir(parents=True, exist_ok=True)
            if any(dest.glob("*.json")):
                parser.error("use a fresh output folder")
            tasks.extend((dest, v, seed, version) for seed in range(38001, 38004) for v in "ABCF")
        with ProcessPoolExecutor(args.jobs) as pool:
            list(pool.map(play, tasks))
    report = summarize(args.folder)
    (args.folder/"audit.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report["totals"], indent=2))
