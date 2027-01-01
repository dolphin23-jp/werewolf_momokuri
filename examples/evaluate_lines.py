"""同じ初票直前の村側視点から、ライン推理の有無で狼2人の推定を比較する。"""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from math import fsum, isclose
from pathlib import Path
from statistics import fmean

from examples.evaluate_discussion import _lines
from examples.evaluate_votes import TARGETS, _snapshots
from momokuri import Role, infer


TACTICS = {"distance": "ライン切り", "feud": "偽装対立", "bus": "身内切り"}


def _predict(view):
    before, after = infer(view, use_lines=False), infer(view)
    if before._possible != after._possible:
        raise ValueError(f"{view.day}日目の席{view.seat}で可能な配役が変わりました")
    predictions = before.wolf_pairs(), after.wolf_pairs()
    for pairs in predictions:
        if not isclose(fsum(pairs.values()), 1) or any(a >= b or p <= 0 for (a, b), p in pairs.items()):
            raise ValueError("狼ペアの確率分布が不正です")
    return view.day, view.seat, view.alive, predictions, after.lines


def _score(distribution, truth):
    """Multiclass Brier uses the sum across all unordered pairs."""
    p = distribution.get(truth, 0)
    return {"probability": p, "top": p >= max(distribution.values()) - 1e-12,
            "brier": (1 - p) ** 2 + fsum(v * v for k, v in distribution.items() if k != truth)}


def _audit(row):
    if row.get("discussion_version") != 1:
        raise ValueError("discussion_version=1 の新しい対局記録が必要です")
    predictions = []

    def observe(game):
        for seat in sorted(game.alive):
            view = game.view(seat)
            if dict(view.known_roles)[seat] not in (*TARGETS["hostile"], Role.BAT):
                predictions.append(_predict(view))

    for _ in _snapshots(row, on_first_ballot=observe):
        pass

    # Truth is joined only after the full replay. Keep both original wolves after executions.
    wolves = tuple(i for i, role in enumerate(row["roles"]) if role == Role.WOLF)
    pairs, affected, last, kinds = [], [], [], defaultdict(Counter)
    observations = []
    for day, seat, alive, forecasts, reads in predictions:
        scores = [_score(dist, wolves) for dist in forecasts]
        pairs.append(scores)
        observations.append({
            "day": day, "seat": seat,
            "before": scores[0]["probability"], "after": scores[1]["probability"],
            "reads": [{"pair": r.pair, "kind": r.kind.value, "points": r.points, "reason": r.reason}
                      for r in reads],
        })
        if reads:
            affected.append(scores)
            for read in reads:
                counts = kinds[read.kind.value]
                counts["observations"] += 1
                counts["true_pair"] += tuple(sorted(read.pair)) == wolves
                counts["positive"] += read.points > 0
        survivors = alive.intersection(wolves)
        if len(survivors) == 1:
            wolf, = survivors
            # Marginals over all pairs, never conditional on who was executed.
            marginals = [{i: fsum(p for pair, p in d.items() if i in pair) for i in alive}
                         for d in forecasts]
            last.append([{"probability": m[wolf], "top": m[wolf] >= max(m.values()) - 1e-12}
                         for m in marginals])

    actions, utterances = [], []
    for line in _lines(row):
        if line["line"] is not None:
            utterances.append({k: line[k] for k in ("day", "actor", "line", "target", "text")})
        if line["tactic"] not in TACTICS:
            continue
        if line["actor"] not in wolves:
            raise ValueError("狼以外が狼の戦術を実行しています")
        partner, = set(wolves) - {line["actor"]}
        keys = ("day", "actor", "tactic", "target", "first_vote", "executed")
        actions.append({"partner": partner, **{k: line[k] for k in keys}})
    return {"variant": row["variant"], "seed": row["seed"], "wolves": wolves, "actions": actions,
            "observations": observations, "utterances": utterances,
            "pairs": pairs, "with_lines": affected, "last_wolf": last, "read_kinds": kinds}


def _metrics(samples, keys):
    data = {"observations": len(samples)}
    for key in keys:
        before, after = (fmean(s[i][key] for s in samples) if samples else None for i in (0, 1))
        data[key] = {"before": before, "after": after, "delta": after - before if samples else None}
    return data


def _summary(games):
    result = {"games": len(games), "by_tactic": {}, "read_kinds": defaultdict(Counter)}
    for name in ("pairs", "with_lines", "last_wolf"):
        keys = ("probability", "top") if name == "last_wolf" else ("probability", "top", "brier")
        result[name] = _metrics([s for g in games for s in g[name]], keys)
    by_day = defaultdict(list)
    for n, game in enumerate(games):
        for kind, counts in game["read_kinds"].items():
            result["read_kinds"][kind].update(counts)
        for a in game["actions"]:
            by_day[a["tactic"], n, a["day"]].append(a)
    for name in TACTICS:
        days = [v for (kind, _, _), v in by_day.items() if kind == name]
        actions = [a for day in days for a in day]
        result["by_tactic"][name] = {
            "days": len(days), "proposals": len(actions),
            "target_partner": sum(a["target"] == a["partner"] for a in actions),
            "first_vote_honored": sum(a["first_vote"] == a["target"] for a in actions),
            "voted_partner": sum(a["first_vote"] == a["partner"] for a in actions),
            "partner_executed_days": sum(any(a["partner"] == a["executed"] for a in d) for d in days),
        }
        if name == "feud":
            result["mutual_feud_days"] = sum(
                len({a["actor"] for a in day if a["target"] == a["partner"]}) == 2 for day in days
            )
    return result


def evaluate(report: dict) -> dict:
    games = []
    for row in report["games"]:
        if row["mode"] == "talk":
            try:
                games.append(_audit(row))
            except (ValueError, KeyError) as exc:
                raise ValueError(f"特殊{row['variant']} seed={row['seed']}　{exc}") from exc
    if not games:
        raise ValueError("会話ありの対局がありません")
    variants = sorted({g["variant"] for g in games})
    summary = {v: _summary([g for g in games if g["variant"] == v]) for v in variants}
    fields = ("variant", "seed", "wolves", "actions", "observations", "utterances")
    detail = [{**_summary([g]), **{k: g[k] for k in fields}} for g in games]
    return {"overall": _summary(games), "summary": summary, "games": detail}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="会話ありの対局を含むベンチマークJSON")
    parser.add_argument("--json", type=Path, help="配役と戦術を含む終局後の検証結果")
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print("ライン推理なし → あり。首位は同率を含みます。Brierスコアは低いほど良好です。")
    for name, data in [*result["summary"].items(), ("全体", result["overall"])]:
        print(f"{name}　{data['games']}局　狼同士が互いを指名して対立を演じた日数 {data['mutual_feud_days']}日")
        for key, label in (("pairs", "狼ペア"), ("with_lines", "ラインの読みあり"), ("last_wolf", "残狼")):
            s = data[key]
            if s["observations"]:
                values = "　".join(f"{title} {s[k]['before']:.5f} → {s[k]['after']:.5f}"
                                   for k, title in (("probability", "正解の確率"), ("top", "首位的中率"),
                                                    ("brier", "Brier")) if k in s)
                print(f"  {label} 延べ{s['observations']}席　{values}")
        for kind, s in data["by_tactic"].items():
            if not s["days"]:
                continue
            print(f"  {TACTICS[kind]} {s['proposals']}件　初票一致{s['first_vote_honored']}件"
                  f"　相方に投票{s['voted_partner']}件　相方処刑{s['partner_executed_days']}/{s['days']}日")
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
