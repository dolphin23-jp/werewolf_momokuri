"""投票直前の村側各席の推測を、終局後に提案者の役職・戦術と照合する。"""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path

from examples.evaluate_discussion import TACTICS, _lines
from examples.evaluate_votes import TARGETS, _snapshots
from momokuri import Role, Speech, infer


KINDS = {"defend": "擁護", "bus": "身内切り", "steer": "誘導"}
EXPECTED = {"defend": "defend", "bus": "bus", "split": "steer", "decoy": "steer"}
HOSTILE = TARGETS["hostile"]


def _observe(game, observations):
    """Only the public transcript and the listener's own view enter the predictions."""
    public = game.view()
    proposals = {e.actor: e.nomination for e in public.events
                 if isinstance(e, Speech) and e.day == public.day and e.nomination is not None}
    for actor, target in proposals.items():
        observations[public.day, actor, target] = []
    for seat in sorted(public.alive):
        view = game.view(seat)
        if dict(view.known_roles)[seat] in (*HOSTILE, Role.BAT) or not (proposals.keys() - {seat}):
            continue
        reads = defaultdict(list)
        after = infer(view)
        before = infer(view, use_intents=False) if after.intents else after
        if before._possible != after._possible:
            raise ValueError("意図の推定で可能な配役が変わりました")
        for r in after.intents:
            if r.day == view.day and r.actor != seat and r.points > 0:
                reads[r.actor, r.target].append(
                    {"kind": r.kind.value, "focus": r.focus, "points": r.points}
                )
        for actor, target in proposals.items():
            if actor != seat:
                observations[view.day, actor, target].append(
                    {"seat": seat, "reads": reads[actor, target],
                     "before": before.hostility(actor), "after": after.hostility(actor)}
                )


def _audit(row):
    if row.get("discussion_version") != 1:
        raise ValueError("discussion_version=1 の新しい対局記録が必要です")
    observations = {}
    for _ in _snapshots(row, on_first_ballot=lambda g: _observe(g, observations)):
        pass

    # Reconstruct the ground truth in a separate replay after all predictions.
    lines = _lines(row)
    for line in lines:
        observers = observations.pop((line["day"], line["actor"], line["target"]))
        kinds = sorted({r["kind"] for o in observers for r in o["reads"]})
        expected = EXPECTED.get(line["tactic"])
        hostile = line["role"] in HOSTILE
        if not observers:
            status = "unobserved"
        elif kinds:
            status = "detected_hostile" if hostile else "false_suspicion"
        else:
            status = "missed_hostile" if hostile else "clear"
        line.update(observers=observers, kinds=kinds, hostile=hostile, status=status,
                    matched=expected in kinds if expected and observers else None)
    if observations:
        raise ValueError("初票時点の提案と検証用の発言記録が一致しません")
    return lines


def _breakdown(lines):
    hostile = sum(p["hostile"] for p in lines)
    return {"proposals": len(lines), "hostile": hostile, "non_hostile": len(lines) - hostile,
            "actual_tactics": dict(sorted(Counter(p["tactic"] or "none" for p in lines).items()))}


def _summary(games, lines):
    eligible = [p for p in lines if p["observers"]]
    flagged = [p for p in eligible if p["kinds"]]
    missed = [p for p in lines if p["status"] == "missed_hostile"]
    pairs = [(p, o) for p in eligible for o in p["observers"]]
    by_kind = {}
    for kind in KINDS:
        subset = [p for p in flagged if kind in p["kinds"]]
        by_kind[kind] = {
            **_breakdown(subset),
            "observer_pairs": sum(any(r["kind"] == kind for r in o["reads"]) for _, o in pairs),
            "matched": sum(EXPECTED.get(p["tactic"]) == kind for p in subset),
        }
    return {
        "games": games, "proposals": len(lines), "unobserved": len(lines) - len(eligible),
        "observer_days": len({(p["variant"], p["seed"], p["day"], o["seat"]) for p, o in pairs}),
        "observer_pairs": len(pairs), "positive_pairs": sum(bool(o["reads"]) for _, o in pairs),
        "flagged": _breakdown(flagged), "by_kind": by_kind,
        "hostile_brier": {
            key: sum((o[key] - p["hostile"]) ** 2 for p, o in pairs) / len(pairs) if pairs else None
            for key in ("before", "after")
        },
        "false_suspicions": sum(p["status"] == "false_suspicion" for p in flagged),
        "missed_hostiles": _breakdown(missed),
        "missed_tactics": sum(p["tactic"] is not None for p in missed),
        "wrong_kind": sum(p["matched"] is False for p in flagged),
        "matched_tactics": sum(p["matched"] is True for p in flagged),
    }


def evaluate(report: dict) -> dict:
    games, lines = Counter(), []
    for row in report["games"]:
        if row["mode"] != "talk":
            continue
        games[row["variant"]] += 1
        try:
            lines.extend(_audit(row))
        except (ValueError, KeyError) as exc:
            raise ValueError(f"特殊{row['variant']} seed={row['seed']}　{exc}") from exc
    if not games:
        raise ValueError("会話ありの対局がありません")
    summary = {v: _summary(n, [p for p in lines if p["variant"] == v]) for v, n in sorted(games.items())}
    return {"summary": summary, "overall": _summary(games.total(), lines), "proposals": lines}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="新形式のベンチマークJSON")
    parser.add_argument("--json", type=Path, help="各席の読みと非公開の戦術を含む終局後の記録")
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print("人外は狼・狂人・スパイ・狐。複数席が同じ提案を疑っても推測の種類ごとに1件と数えます。")
    print("対立をあおる戦術と疑いをそらす戦術は、いずれも「誘導」と照合します。")
    for label, s in [*result["summary"].items(), ("全体", result["overall"])]:
        print(f"{label}　{s['games']}局　提案{s['proposals']}件（観測者なし{s['unobserved']}件）"
              f"　観測した村側は延べ{s['observer_days']}人　疑いあり{s['positive_pairs']}/{s['observer_pairs']}組（席×提案）")
        print(f"  疑われた提案{s['flagged']['proposals']}件　人外{s['flagged']['hostile']}件　誤疑い{s['false_suspicions']}件"
              f"　人外の見逃し{s['missed_hostiles']['proposals']}件（戦術あり{s['missed_tactics']}件）")
        print(f"  戦術の種類が一致{s['matched_tactics']}件　別の戦術と推測{s['wrong_kind']}件")
        scores = s["hostile_brier"]
        if s["observer_pairs"]:
            print(f"  提案者の人外確率のBrierスコア（低いほど良好）"
                  f"　意図の推定なし {scores['before']:.6f} → あり {scores['after']:.6f}")
        for kind, data in s["by_kind"].items():
            detail = "・".join(f"{TACTICS.get(t, '戦術なし')}{n}件" for t, n in data["actual_tactics"].items())
            print(f"  {KINDS[kind]}と推測 {data['proposals']}件　実際に人外 {data['hostile']}件　{detail}")
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
