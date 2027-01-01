"""終局後に各席の視点で投票提案を再現し、戦術と実際の投票結果を照合する。"""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path

from examples.benchmark import _rate, _show
from examples.evaluate_votes import _snapshots
from momokuri import Phase, propose_plan
from momokuri.claims import NAMES


TACTICS = {
    "defend": "仲間の擁護", "bus": "身内切り", "split": "対立をあおる", "decoy": "疑いをそらす",
    "distance": "ライン切り", "feud": "偽装対立",
}


def _lines(row):
    if row.get("discussion_version") != 1:
        raise ValueError("議論の検証には discussion_version=1 の対局記録が必要です")
    lines = []

    def observe(view, event):
        if view.seat != event.actor or view.day != event.day or view.phase is not Phase.DAY:
            raise ValueError("発言前の本人の視点が必要です")
        plan = propose_plan(view)
        actual = event.nomination, event.text, event.reason, event.trust, event.cites
        if plan is None or (plan.target, plan.text, plan.reason, plan.trust, plan.cites) != actual:
            raise ValueError(f"{event.day}日目の席{event.actor}の提案を再現できません")
        lines.append({
            "variant": view.variant, "seed": row["seed"], "day": event.day,
            "actor": event.actor, "role": dict(view.known_roles)[event.actor].value,
            "target": plan.target, "focus": plan.focus, "text": event.text,
            "tactic": plan.tactic.value if plan.tactic is not None else None,
            "read": plan.read.kind.value if plan.read else None,
            "line": plan.line.kind.value if plan.line else None,
            "cites": plan.cites,
            "previous": plan.previous, "previous_alive": plan.previous in view.alive,
        })

    # Finish the validated replay before joining private plans to later ballots.
    for _ in _snapshots(row, on_nomination=observe):
        pass
    if len(lines) != len(row["nominations"]):
        raise ValueError("再現した投票提案の件数が記録と異なります")
    first = {b["day"]: dict(b["votes"]) for b in row["ballots"] if b["round"] == 1}
    executed = {b["day"]: b["executed"] for b in row["ballots"]}
    for line in lines:
        line["first_vote"] = first[line["day"]][line["actor"]]
        line["executed"] = executed[line["day"]]
    return lines


def _summary(games, lines):
    previous = [line for line in lines if line["previous_alive"]]
    same = sum(line["target"] == line["previous"] for line in previous)
    tactical = [line for line in lines if line["tactic"] is not None]
    groups = defaultdict(list)
    for line in tactical:
        groups[line["tactic"]].append(line)

    def matches(rows, key):
        return _rate(sum(r["target"] == r[key] for r in rows), len(rows))

    def roles(rows):
        return dict(sorted(Counter(r["role"] for r in rows).items()))

    return {
        "games": games, "nominations": len(lines), "tactics": len(tactical),
        "continued": same, "revised": len(previous) - same,
        "first_vote_honored": matches(lines, "first_vote"),
        "tactic_executions": matches(tactical, "executed"),
        "tactics_by_role": roles(tactical),
        "by_tactic": {
            name: {"count": len(rows), "roles": roles(rows),
                   "first_vote_honored": matches(rows, "first_vote"),
                   "executions": matches(rows, "executed")}
            for name, rows in sorted(groups.items())
        },
    }


def evaluate(report: dict) -> dict:
    """Return a post-game audit. Never pass these private tactics to playing seats."""
    games, lines = Counter(), []
    for row in report["games"]:
        if row["mode"] != "talk":
            continue
        games[row["variant"]] += 1
        try:
            lines.extend(_lines(row))
        except (ValueError, KeyError) as exc:
            raise ValueError(f"特殊{row['variant']} seed={row['seed']}　{exc}") from exc
    if not games:
        raise ValueError("会話ありの対局がありません")
    summary = {v: _summary(n, [r for r in lines if r["variant"] == v]) for v, n in sorted(games.items())}
    return {"summary": summary, "overall": _summary(games.total(), lines), "lines": lines}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="新形式のベンチマークJSON")
    parser.add_argument("--json", type=Path, help="役職と非公開の戦術を含む検証結果の保存先")
    args = parser.parse_args()
    try:
        report = evaluate(json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print("継続・変更は前回の提案先が生存中の場合のみ集計します。")
    for label, data in [*report["summary"].items(), ("全体", report["overall"])]:
        print(f"{label}　{data['games']}局　提案{data['nominations']}件"
              f"　継続{data['continued']}件　変更{data['revised']}件"
              f"　初回投票との一致 {_show(data['first_vote_honored'])}")
        print(f"  戦術付き提案 {data['tactics']}件　当日の処刑先と一致 {_show(data['tactic_executions'])}")
        for name, stats in data["by_tactic"].items():
            breakdown = "・".join(f"{NAMES[r]}{n}件" for r, n in stats["roles"].items())
            print(f"    {TACTICS[name]} {stats['count']}件（{breakdown}）　処刑先と一致 {_show(stats['executions'])}")
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
