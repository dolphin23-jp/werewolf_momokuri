"""Compare completed Phase 21 and Phase 29 journals, paired by setup and seats."""
from argparse import ArgumentParser
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import mean

from examples.quality import measure
from momokuri.record import PHASE29, PHASE21


def observe(state):
    """Use the post-game review only. No access to these labels during play."""
    roles = state["roles"]
    review = state["review"]
    pack = {i for i, role in enumerate(roles) if role == "wolf"}
    won = state["outcome"]["side"] == "wolves"
    counts = measure(state)
    counts["wolves"] = int(won)
    if state["outcome"]["side"] == "fox":
        if not pack.intersection(state["alive"]):
            counts["fox_last_wolf"] = 1
        elif state["events"][-1]["type"] == "ballot":
            counts["fox_day_parity"] = 1
        else:
            counts["fox_night_parity"] = 1
    votes = {(d["day"], d["round"], d["actor"]): d for d in review["decisions"]
             if d["kind"] == "vote"}
    opening = [votes[2, 1, i] for i in sorted(pack)]
    forecasts = [next(o["win"] for o in d["ranking"] if o["target"] == d["target"])
                 for d in opening]
    # One observation per game, not two independent results for the two wolves.
    counts["forecast"] = mean(forecasts)
    counts["brier"] = (counts["forecast"] - won) ** 2
    counts["rally_votes"] = sum(d["criterion"] == "rally" for d in votes.values())
    counts["rally_games"] = int(counts["rally_votes"] > 0)
    counts["rally_spoken"] = int(any(p["tactic"] == "rally" for p in review["plans"]))
    counts["day2_rally"] = int(any(d["criterion"] == "rally" for d in opening))
    counts["day2_rally_saved"] = counts["day2_rally"] * (1 - counts["day2_wolf"])
    if counts["day2_rally_saved"]:
        counts["saved_won"] = int(won)
        counts["saved_fox"] = int(state["outcome"]["side"] == "fox")
    ledger = {}
    for e in state["events"]:
        if e["type"] == "speech":
            actor, claim = e["actor"], e["claim"]
            if claim:
                if claim["retract"] or claim["role"] != "seer":
                    ledger.pop(actor, None)
                elif claim["target"] is not None:
                    ledger.setdefault(actor, {})[claim["target"]] = claim["is_wolf"]
                if not claim["retract"] and claim["role"] == "hunter" and actor in pack:
                    counts["fake_hunter"] = 1
                    counts["fake_entries"] += claim["night"] is not None
            msg = e["dialogue"] or {}
            if msg.get("kind") == "ask":
                counts["ask_low"] += msg["to"] in (1, 2)
            continue
        if e["type"] != "ballot" or e["round"] != 1:
            continue
        cast = dict(e["votes"])
        living = pack & cast.keys()
        if e["day"] == 2:
            for i in cast:
                if roles[i] == "madman":
                    counts["mad_voted"] += 1
                    counts["mad_on_wolf"] += cast[i] in pack
                    counts["mad_joined"] += cast[i] in {cast[w] for w in pack} - pack
        if len(cast) == 5 and len(living) == 2 and not counts["five"]:
            counts["five"] = 1
            counts["five_split"] = int(len({cast[w] for w in pack}) > 1)
        if len(cast) == 2 * len(living) + 1 and any(roles[i] == "madman" for i in cast):
            counts["pp_games"] = 1
            counts["pp_loss"] = int(not won)
        for w in living:
            reports = ledger.get(w, {})
            if reports.get(cast[w]) is False:
                counts["own_white"] += 1
                account = votes[e["day"], 1, w]["memory"]["account"]
                counts["white_conflict"] += "狼を狙" in account or "潜伏狼" in account
            black = {i for i, b in reports.items() if b and i in cast}
            if black:
                counts["own_black"] += 1
                counts["skipped_black"] += cast[w] not in black

    if counts["fake_hunter"]:
        counts["fake_won"] = int(won)
    if "spy" in roles:
        counts["spies"] = 1
        counts["spy_in_play"] = int(any(d["kind"] == "depart" and d["day"] == 2
                                          for d in review["decisions"]))
        counts["spy_early"] = int(any(n["night"] == 2 and n["departed"] is not None
                                      for n in review["reports"]))
        counts["spy_left"] = int(bool(review["departed"]))
        counts["spy_won"] = int(roles.index("spy") in state["outcome"]["winners"])
    previous = None
    for night in review["reports"]:
        if night["night"] < 2:
            continue
        target = night["attack"]
        counts["attacks"] += 1
        counts["helper_bite"] += roles[target] in ("madman", "spy")
        if state["variant"] == "B":
            continue  # No hunters or foxes in B.
        counts["acf_attacks"] += 1
        blocked = any(i == target for _, i in night["guards"])
        counts["overlap"] += blocked
        if previous and not previous["deaths"] and previous["departed"] is None:
            day = night["night"]
            alive = next(dict(e["votes"]) for e in state["events"]
                         if e["type"] == "ballot" and e["day"] == day)
            executed = next((e["executed"] for e in state["events"]
                             if e["type"] == "ballot" and e["day"] == day
                             and e["executed"] is not None), None)
            if previous["attack"] in alive and previous["attack"] != executed:
                counts["repeat_possible"] += 1
                counts["repeat"] += previous["attack"] == target
                counts["repeat_overlap"] += previous["attack"] == target and blocked
        previous = night
    return counts


def pair(baseline, current, variant, seed):
    for state, version in ((baseline, PHASE21), (current, PHASE29)):
        record = state["record"]
        expected = dict(variant=variant, seed=seed, human=None, requested=None, samples=4)
        if (state["variant"] != variant or record["format"] != version
                or record["setup"] != expected or state["phase"] != "ended"):
            raise ValueError(f"{variant}{seed} 測定条件か記録の版が異なります")
    if baseline["roles"] != current["roles"]:
        raise ValueError(f"{variant}{seed} 両版で配役が異なります")
    return observe(baseline), observe(current)


def compare(baseline, current, start, games, output=None):
    rows = []
    results = {v: {k: Counter() for k in ("phase21", "phase29", "paired")} for v in "ABCF"}
    results["total"] = {k: Counter() for k in ("phase21", "phase29", "paired")}
    for v in "ABCF":
        for seed in range(start, start + games):
            states = [json.loads((folder / f"{v}{seed}.json").read_text(encoding="utf-8"))
                      for folder in (baseline, current)]
            old, new = pair(*states, v, seed)
            change = ("gained" if new["wolves"] else "lost") if old["wolves"] != new["wolves"] else "same"
            for stats in (results[v], results["total"]):
                stats["phase21"].update(old)
                stats["phase29"].update(new)
                stats["paired"][change] += 1
            for state, counts in zip(states, (old, new)):
                rows.append(dict(variant=v, seed=seed, version=state["record"]["format"],
                                 outcome=state["outcome"]["side"], **counts))
    if output:
        fields = ["variant", "seed", "version", "outcome"]
        fields += sorted(set().union(*rows) - set(fields))
        with output.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fields, restval=0)
            writer.writeheader()
            writer.writerows(rows)
    return results


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--current", required=True, type=Path)
    parser.add_argument("--seed", default=7201, type=int)
    parser.add_argument("--games", default=64, type=int, help="matches per variant per version")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    if args.games < 1 or not 0 <= args.seed <= 2**32 - args.games:
        parser.error("specify a valid range of seeds")
    print(json.dumps(compare(args.baseline, args.current, args.seed, args.games, args.csv),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
