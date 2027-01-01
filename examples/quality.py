"""Count observable behavior in complete browser-mode observation matches."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from momokuri.ballot import VILLAGE
from momokuri.events import Speech
from momokuri.voices import voice


def measure(state):
    if not state["outcome"] or state["human"] is not None:
        raise ValueError("終局した観戦記録を指定してください")
    roles = state["roles"]
    events = state["events"]
    counts = Counter(games=1)
    counts[state["variant"] + "/" + state["outcome"]["side"]] += 1
    decisions = {(d["day"], d["round"], d["actor"]): d for d in state["review"]["decisions"]
                 if d["kind"] == "vote"}
    for ballot in events:
        if ballot["type"] != "ballot" or ballot["round"] != 1:
            continue
        day = ballot["day"]
        votes = dict(ballot["votes"])
        speeches = [e for e in events if e["type"] == "speech" and e["day"] == day]
        calls = {e["actor"]: e for e in speeches if e["nomination"] is not None}
        if day == 2:
            executed = next((e["executed"] for e in events if e["type"] == "ballot"
                             and e["day"] == day and e["executed"] is not None), None)
            reports = {e["claim"]["target"] for e in speeches if e["claim"]
                       and roles[e["actor"]] == "seer" and e["claim"]["is_wolf"]}
            wolves = [i for i in votes if roles[i] == "wolf"]
            if len(wolves) == 2:
                counts["two_wolves"] += 1
                counts["wolf_together"] += votes[wolves[0]] == votes[wolves[1]]
            counts["day2_wolf"] += executed is not None and roles[executed] == "wolf"
            counts["day2_black"] += bool(reports)
            counts["day2_hit"] += executed in reports
        counts["days"] += 1
        counts["runoffs"] += ballot["executed"] is None
        if len(votes) == 3:
            counts["three"] += 1
            counts["three_no_candidate"] += not calls
        for i, e in calls.items():
            target = e["nomination"]
            decision = decisions[day, 1, i]
            if decision["target"] != votes[i]:
                raise ValueError("投票の記録が一致しません")
            changed = target != votes[i]
            counts["proposed"] += 1
            counts["changed"] += changed
            if changed and decision.get("memory", {}).get("account"):
                counts["change_recorded"] += 1
            if roles[i] in VILLAGE:
                counts["village"] += 1
                counts["village_changed"] += changed
                # Keep the same four rendered phrases as the Phase 15 review.
                if any(w in e["text"] for w in ("吊りたい", "投票したい", "入れたい", "票を入れたい")):
                    counts["explicit"] += 1
                    counts["explicit_changed"] += changed
            if (e["dialogue"] or {}).get("kind") == "agree":
                counts["agreed"] += 1
                counts["agreement_changed"] += changed
            if roles[i] == "seer" and any(
                x["actor"] == i and x["claim"] and x["claim"]["is_wolf"]
                and x["claim"]["target"] == target for x in speeches
            ):
                counts["black"] += 1
                counts["black_changed"] += changed
                if state["variant"] == "B":
                    counts["B_black"] += 1
                    counts["B_black_changed"] += changed
        for j, e in enumerate(speeches, 1):
            msg = e["dialogue"]
            if not msg or msg["kind"] not in ("ask", "ballot"):
                continue
            answer = next((a for a in speeches[j:] if a["actor"] == msg["to"] and a["dialogue"]
                           and a["dialogue"]["reply_to"] == j), None)
            if msg["kind"] == "ask":
                counts["asks"] += 1
                counts["specific"] += answer is not None and answer["dialogue"]["target"] is not None
            else:
                counts["questions"] += 1
                if answer:
                    counts["answers"] += 1
                    counts["generic"] += any(t in answer["text"] for t in
                                             ("決め手", "同票の後", "議論で挙げた"))
                    target = msg["target"]
                    notes = [d for (when, _, seat), d in decisions.items()
                             if when == day - 1 and seat == msg["to"]
                             and (target is None or d["target"] == target)]
                    if notes:
                        last = max(notes, key=lambda d: d["round"])
                        memory = last.get("memory")
                        if memory:
                            expected = voice(Speech(day, answer["actor"], memory["account"], 0))
                            if answer["text"].endswith(expected):
                                counts["recall"] += 1
                                counts["covered"] += memory["cover"]
                            else:
                                counts["missing_reason"] += 1
    return counts


def scan(folder, start, games):
    totals = Counter()
    rosters = {}
    versions = set()
    for variant in "ABCF":
        for seed in range(start, start + games):
            state = json.loads((folder / f"{variant}{seed}.json").read_text(encoding="utf-8"))
            record = state["record"]
            setup = record["setup"]
            if (state["variant"], setup["variant"], setup["seed"], setup["samples"]) != (
                    variant, variant, seed, 4):
                raise ValueError("配役または測定条件が一致しません")
            versions.add(record["format"])
            rosters[variant, seed] = state["roles"]
            totals.update(measure(state))
    if len(versions) != 1:
        raise ValueError("記録の版を混在させないでください")
    return dict(version=versions.pop(), counts=totals), rosters


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--seed", type=int, default=2101)
    parser.add_argument("--games", type=int, default=16)
    args = parser.parse_args()
    current, rosters = scan(args.folder, args.seed, args.games)
    report = {"current": current}
    if args.baseline:
        baseline, old = scan(args.baseline, args.seed, args.games)
        if rosters != old:
            raise ValueError("同じシードの役職が一致しません")
        report["baseline"] = baseline
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
