"""反論の前後で、当事者以外の生存者が回答者をどう見たか集計する。"""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

from examples.evaluate_votes import TARGETS, _snapshots
from momokuri import Phase, Role, infer
from momokuri.rebuttal import speeches


EPSILON = 1e-9
METRICS = ("wolf", "hostile")


def _exchange(game, event, seed):
    reply = event.rebuttal
    question = speeches(game.view().events, event.day)[reply.reply_to - 1]
    listeners = []
    for seat in sorted(game.alive - {question.actor, event.actor}):
        after = game.view(seat)
        before = replace(after, events=after.events[:-1], phase=Phase.DAY,
                         minutes=after.minutes + event.minutes)
        left, right = infer(before), infer(after)
        # Check the actual roster masks. Equal counts could hide substitutions.
        if left._possible != right._possible:
            raise ValueError(f"{event.day}日目の反論で席{seat}の配役候補が変化しました")
        old, new = left.distribution(event.actor), right.distribution(event.actor)
        listener = {"seat": seat, "rosters": left.count}
        for key in METRICS:
            listener[key] = {"before": sum(old[r] for r in TARGETS[key]),
                             "after": sum(new[r] for r in TARGETS[key])}
        listeners.append(listener)
    return {
        "variant": game.variant, "seed": seed, "day": event.day, "reply_to": reply.reply_to,
        "questioner": question.actor, "question": question.text, "respondent": event.actor,
        "reply": event.text, "kind": reply.kind.value, "listeners": listeners,
    }


def _score(counts, exchange, truth):
    counts["replies"] += 1
    for listener in exchange["listeners"]:
        counts["listeners"] += 1
        change = listener["hostile"]["after"] - listener["hostile"]["before"]
        if abs(change) <= EPSILON:
            counts["unchanged"] += 1
        else:
            counts["increased" if change > 0 else "decreased"] += 1
        for key in METRICS:
            for when, probability in listener[key].items():
                counts[key, when] += (probability - (truth in TARGETS[key])) ** 2


def _summary(counts):
    n = counts["listeners"]
    fields = ("games", "replies", "listeners", "decreased", "increased", "unchanged")
    result = {k: counts[k] for k in fields}
    for key in METRICS:
        old, new = (counts[key, when] / n if n else None for when in ("before", "after"))
        result[key] = {"before": old, "after": new, "delta": new - old if n else None}
    return result


def evaluate(report: dict) -> dict:
    """Post-game only. Each observation is one listener hearing one reply."""
    totals, exchanges = defaultdict(Counter), []
    for row in report["games"]:
        if row["mode"] != "talk":
            continue
        counts = totals[row["variant"]]
        counts["games"] += 1

        def observe(game, event):
            exchange = _exchange(game, event, row["seed"])
            exchanges.append(exchange)
            _score(counts, exchange, Role(row["roles"][event.actor]))

        try:
            for _ in _snapshots(row, on_rebuttal=observe):
                pass
        except ValueError as exc:
            raise ValueError(f"特殊{row['variant']} seed={row['seed']}　{exc}") from exc
    if not totals:
        raise ValueError("会話ありの対局がありません")
    return {"summary": {v: _summary(c) for v, c in sorted(totals.items())},
            "overall": _summary(sum(totals.values(), Counter())), "exchanges": exchanges}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="ベンチマークJSON")
    parser.add_argument("--json", type=Path, help="終局後の各席の推定確率を含む結果の保存先")
    args = parser.parse_args()
    scores = evaluate(json.loads(args.report.read_text(encoding="utf-8")))
    print("回答者が狼・狂人・スパイ・狐のいずれかである確率の変化。Brierスコアは低いほど良好。")
    for label, data in [*scores["summary"].items(), ("全体", scores["overall"])]:
        print(f"{label}　{data['games']}局　反論{data['replies']}件　第三者延べ{data['listeners']}席"
              f"　低下{data['decreased']}　上昇{data['increased']}　不変{data['unchanged']}")
        if data["listeners"]:
            for key, title in zip(METRICS, ("狼", "狼・狂人・スパイ・狐")):
                s = data[key]
                print(f"  {title}　{s['before']:.6f} → {s['after']:.6f}（差 {s['delta']:+.6f}）")
    if args.json:
        args.json.write_text(json.dumps(scores, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
