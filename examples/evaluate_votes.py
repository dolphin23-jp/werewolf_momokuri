"""固定対局の公開情報で、過去の投票を推理に使う効果を測る。"""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path

from momokuri import Claim, Game, Phase, ReasonKind, Role, VoteReason, infer


TARGETS = {
    "wolf": (Role.WOLF,),
    "fox": (Role.FOX,),
    "hostile": (Role.WOLF, Role.MADMAN, Role.SPY, Role.FOX),
}


def _snapshots(row):
    """Replay with the controller, yielding only unrevealed public observations."""
    game = Game(row["variant"], seed=row["seed"], roles=tuple(map(Role, row["roles"])))
    citations = {}
    for item in row.get("arguments", ()):
        key = item["day"], item["actor"], item["target"]
        source = item["reason"]
        reason = VoteReason(**{**source, "kind": ReasonKind(source["kind"])})
        if reason.actor != item["target"] or key in citations:
            raise ValueError("投票提案と根拠が一致しません")
        citations[key] = reason
    for night in row["nights"]:
        game.resolve_night(
            attack=night["attack"], divinations=dict(night["divinations"]),
            guards=dict(night["guards"]), revive=night["revival_target"],
            depart=night["departure_requested"],
        )
        if game.reports[-1].revived != night["revived"]:
            raise ValueError("蘇生結果が記録と異なります")
        if game.phase is Phase.ENDED:
            break
        day = game.day
        for c in row["claims"]:
            if c["day"] == day:
                game.claim(c["actor"], Claim(Role(c["role"]), c["night"], c["target"],
                                             c["is_wolf"], c["retract"]))
        for n in row["nominations"]:
            if n["day"] == day:
                reason = citations.pop((day, n["actor"], n["target"]), None)
                if reason:
                    game.challenge(n["actor"], reason)
                else:
                    game.nominate(n["actor"], n["target"], f"席{n['target']}を推します。")
        if day >= 3 and game.phase is Phase.DAY:
            yield game.view()
        for ballot in row["ballots"]:
            if ballot["day"] == day:
                for voter, target in ballot["votes"]:
                    game.vote(voter, target)
    if citations:
        raise ValueError("対応する投票提案のない根拠があります")
    if (game.outcome is None or game.outcome.side != row["side"]
            or game.alive != set(row["alive"]) or game.outcome.winners != set(row["winners"])):
        raise ValueError("終局結果が記録と異なります")


def _scores(totals):
    n = totals["predictions"]
    result = {key: totals[key] for key in ("games", "snapshots", "predictions")}
    for name in TARGETS:
        before, after = (totals[name, enabled] / n if n else None for enabled in (False, True))
        result[name] = {"before": before, "after": after, "delta": after - before if n else None}
    return result


def evaluate(report: dict) -> dict:
    """Paired binary Brier scores, weighting each living seat on each day equally."""
    totals = defaultdict(Counter)
    for row in report["games"]:
        if row["mode"] != "talk":
            continue
        counts = totals[row["variant"]]
        counts["games"] += 1
        try:
            for view in _snapshots(row):
                counts["snapshots"] += 1
                beliefs = [infer(view, use_votes=enabled) for enabled in (False, True)]
                for seat in sorted(view.alive):
                    predictions = [b.distribution(seat) for b in beliefs]
                    truth = Role(row["roles"][seat])
                    counts["predictions"] += 1
                    for name, roles in TARGETS.items():
                        for enabled, p in zip((False, True), predictions):
                            counts[name, enabled] += (sum(p[r] for r in roles) - (truth in roles)) ** 2
        except ValueError as exc:
            raise ValueError(f"特殊{row['variant']} seed={row['seed']}　{exc}") from exc
    if not totals:
        raise ValueError("会話ありの対局がありません")
    return {"summary": {v: _scores(c) for v, c in sorted(totals.items())},
            "overall": _scores(sum(totals.values(), Counter()))}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="ベンチマークJSON")
    parser.add_argument("--json", type=Path, help="スコアの保存先")
    args = parser.parse_args()
    scores = evaluate(json.loads(args.report.read_text(encoding="utf-8")))
    print("3日目以降の初回投票前。Brierスコアは投票情報なし → あり。低いほど良好。")
    for label, data in [*scores["summary"].items(), ("全体", scores["overall"])]:
        print(f"{label}　{data['games']}局　{data['snapshots']}局面　延べ{data['predictions']}席")
        if data["predictions"]:
            for key, title in zip(TARGETS, ("狼", "狐", "狼・狂・スパイ・狐")):
                s = data[key]
                print(f"  {title}　{s['before']:.6f} → {s['after']:.6f}（差 {s['delta']:+.6f}）")
    if args.json:
        args.json.write_text(json.dumps(scores, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
