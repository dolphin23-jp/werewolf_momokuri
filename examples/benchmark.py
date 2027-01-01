"""同じ村・シード・配役で、会話なしと会話ありを1局ずつ比較する。"""

import json
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from statistics import fmean

from momokuri import Ballot, Cause, Game, Role, Side, Silence, Speech, Whisper
from momokuri.autoplay import play
from momokuri.claims import NAMES


MODES = ("silent", "talk")
SIDE_NAMES = {Side.VILLAGE: "村", Side.WOLVES: "狼", Side.FOX: "狐", Side.DRAW: "引分"}


def _speech_order(events):
    """Each typed entry consumes the next record of its kind; keep text only once."""
    for e in events:
        if isinstance(e, Silence):
            yield [e.day, None, "silence", 120, None]
        elif isinstance(e, Speech):
            if e.rebuttal is not None:
                kind = "rebuttal"
            elif e.reason is not None:
                kind = "challenge"
            elif e.nomination is not None:
                kind = "nomination"
            elif e.claim is not None:
                kind = "claim"
            else:
                kind = "speech"
            text = None if kind in ("challenge", "rebuttal") else e.text
            yield [e.day, e.actor, kind, e.minutes, text, e.trust]


def _record(game: Game, seed: int, mode: str) -> dict:
    """Inspect the controller only after play. These records contain spoilers."""
    if game.outcome is None:
        raise RuntimeError("未終局")
    events = game.view().events
    claims = [
        {"day": e.day, "actor": e.actor, **asdict(e.claim)}
        for e in events if isinstance(e, Speech) and e.claim is not None
    ]
    nominations = [e for e in events if isinstance(e, Speech) and e.nomination is not None]
    rebuttals = [
        {"day": e.day, "actor": e.actor, "text": e.text, **asdict(e.rebuttal)}
        for e in events if isinstance(e, Speech) and e.rebuttal is not None
    ]
    # Read each message at the sender only. Recipients also have a copy.
    whispers = sorted((w for i, role in enumerate(game.roles) if role is Role.WOLF
                       for w in game.view(i).private if isinstance(w, Whisper) and w.actor == i),
                      key=lambda w: (w.night, w.actor))
    # First declaration per seat and role, independent of repeated reports.
    declared = {(c["actor"], c["role"]) for c in claims if not c["retract"]}
    return {
        "discussion_version": 1,
        "variant": game.variant, "seed": seed, "mode": mode,
        "roles": [r.value for r in game.roles], "day": game.day,
        "side": game.outcome.side.value, "winners": sorted(game.outcome.winners),
        "alive": sorted(game.alive), "departed": sorted(game.departed),
        "claims": claims, "co": len(declared),
        "bluffs": sum(game.roles[i] != role for i, role in declared),
        "nominations": [{"day": e.day, "actor": e.actor, "target": e.nomination,
                         **({"cites": e.cites} if e.cites else {})}
                        for e in nominations],
        "arguments": [
            {"day": e.day, "actor": e.actor, "target": e.nomination,
             "text": e.text, "reason": asdict(e.reason)}
            for e in nominations if e.reason is not None
        ],
        "rebuttals": rebuttals,
        **({"speech_order": list(_speech_order(events))} if rebuttals or nominations else {}),
        "whispers": [asdict(w) for w in whispers],
        "ballots": [asdict(e) for e in events if isinstance(e, Ballot)],
        "nights": [asdict(r) for r in game.reports],
    }


def _pair(task: tuple[str, int, int]) -> list[dict]:
    variant, seed, samples = task
    rows = []
    for mode in MODES:
        try:
            game = play(variant, seed=seed, samples=samples, talk=mode == "talk")
            rows.append(_record(game, seed, mode))
        except Exception as exc:
            raise RuntimeError(f"特殊{variant} seed={seed} mode={mode} で対局失敗") from exc
    if rows[0]["roles"] != rows[1]["roles"]:
        raise RuntimeError(f"特殊{variant} seed={seed} でペアの配役が不一致")
    return rows


def _rate(count: int, total: int) -> dict:
    return {"count": count, "total": total, "rate": count / total if total else None}


def _summary(rows: list[dict]) -> dict:
    n = len(rows)
    dealt = Counter(role for row in rows for role in row["roles"])
    won = Counter(row["roles"][i] for row in rows for i in row["winners"])
    sides = Counter(row["side"] for row in rows)
    co = sum(row["co"] for row in rows)
    bluffs = sum(row["bluffs"] for row in rows)
    kinds = Counter(a["reason"]["kind"] for row in rows for a in row.get("arguments", ()))
    replies = Counter(r["kind"] for row in rows for r in row.get("rebuttals", ()))
    nights = [night for row in rows for night in row["nights"]]
    survivors = Counter(row["roles"][i] for row in rows for i in row["alive"])
    causes = Counter(cause for night in nights for _, cause in night["deaths"])
    return {
        "games": n, "mean_days": fmean(row["day"] for row in rows),
        "sides": {side.value: _rate(sides[side], n) for side in Side},
        "role_wins": {r.value: _rate(won[r], dealt[r]) for r in Role if dealt[r]},
        "seat0_wins": _rate(sum(0 in r["winners"] for r in rows), n),
        "co": co, "co_per_game": co / n,
        "games_with_co": _rate(sum(r["co"] > 0 for r in rows), n),
        "bluffs": bluffs, "bluffs_per_game": bluffs / n,
        "games_with_bluffs": _rate(sum(r["bluffs"] > 0 for r in rows), n),
        "bluff_share": _rate(bluffs, co),
        "arguments": kinds.total(), "argument_kinds": dict(sorted(kinds.items())),
        "games_with_arguments": _rate(sum(bool(r.get("arguments")) for r in rows), n),
        "rebuttals": replies.total(), "rebuttal_kinds": dict(sorted(replies.items())),
        "games_with_rebuttals": _rate(sum(bool(r.get("rebuttals")) for r in rows), n),
        "bat_survival": _rate(survivors[Role.BAT], dealt[Role.BAT]),
        "substitutions": _rate(causes[Cause.SUBSTITUTE], dealt[Role.SLAVE]),
        "revivals": _rate(sum(r["revived"] is not None for r in nights),
                          sum(r["revival_target"] is not None for r in nights)),
        "spy_departures": _rate(sum(len(r["departed"]) for r in rows), dealt[Role.SPY]),
        "spy_requests": sum(r["departure_requested"] for r in nights),
    }


def _compare(pairs: list[list[dict]]) -> dict:
    # Every pair starts at the same morning. Later ballots can have different
    # electorates or no counterpart, so only compare the first votes directly.
    changed = total = 0
    for a, b in pairs:
        if a["ballots"] and b["ballots"]:
            left, right = (dict(row["ballots"][0]["votes"]) for row in (a, b))
            if left.keys() != right.keys():
                raise RuntimeError(f"初回投票者が不一致 seed={a['seed']}")
            changed += sum(left[i] != right[i] for i in left)
            total += len(left)
    paired = {"pairs": len(pairs), "first_vote_changes": _rate(changed, total)}
    for field in ("side", "winners"):
        changed = [a["seed"] for a, b in pairs if a[field] != b[field]]
        paired[f"{field}_flips"] = _rate(len(changed), len(pairs))
        paired[f"{field}_flip_seeds"] = changed
    return {
        "silent": _summary([a for a, _ in pairs]),
        "talk": _summary([b for _, b in pairs]),
        "paired": paired,
    }


def run(variants: str = "ABCF", *, games: int = 1, seed: int = 31,
        samples: int = 8, jobs: int = 1) -> dict:
    """Return a deterministic report in variant, seed, then mode order."""
    if min(games, samples, jobs) < 1:
        raise ValueError("games, samples and jobs must be positive")
    if not variants or any(v not in "ABCF" for v in variants) or len(set(variants)) != len(variants):
        raise ValueError("variants must contain distinct letters from ABCF")
    tasks = [(v, s, samples) for v in variants for s in range(seed, seed + games)]
    if jobs == 1:
        pairs = list(map(_pair, tasks))
    else:
        with ProcessPoolExecutor(max_workers=min(jobs, len(tasks))) as pool:
            pairs = list(pool.map(_pair, tasks))
    return {
        "config": {"variants": list(variants), "games_per_variant": games,
                   "seed": seed, "samples": samples},
        "summary": {v: _compare(pairs[i * games:(i + 1) * games])
                    for i, v in enumerate(variants)},
        "games": [row for pair in pairs for row in pair],
    }


def _show(metric: dict) -> str:
    if not metric["total"]:
        return "対象なし"
    return f"{metric['count']}/{metric['total']}({metric['rate']:.1%})"


def print_summary(report: dict) -> None:
    config = report["config"]
    print(f"各村{config['games_per_variant']}組　開始シード{config['seed']}　"
          f"候補ごとの初回試行数{config['samples']}")
    print("個人勝率は初日席を含む延べ配役数で集計。COは各局で同じ席・同じ役職を1件とします。")
    for variant, result in report["summary"].items():
        print(f"\n【特殊{variant}】")
        for mode, label in (("silent", "会話なし"), ("talk", "会話あり")):
            data = result[mode]
            print(f"{label}　平均終局日 {data['mean_days']:.2f}日目")
            print("  " + "　".join(name + _show(data["sides"][side])
                                   for side, name in SIDE_NAMES.items()))
            print("  個人勝率　" + "　".join(NAMES[r] + _show(rate)
                                       for r, rate in data["role_wins"].items()))
            print(f"  CO {data['co']}件（{data['co_per_game']:.2f}件/局）"
                  f"　騙り {data['bluffs']}件（{data['bluffs_per_game']:.2f}件/局）"
                  f"　騙りがあった局 {_show(data['games_with_bluffs'])}")
            print(f"  根拠付きの投票提案 {data['arguments']}件"
                  f"　提案があった局 {_show(data['games_with_arguments'])}")
            print(f"  反論 {data['rebuttals']}件　反論があった局 {_show(data['games_with_rebuttals'])}")
            metric, description = {
                "A": ("bat_survival", "蝙蝠の終局時生存"),
                "B": ("substitutions", "奴隷が身代わりになった局"),
                "C": ("revivals", "蘇生成功/試行"),
                "F": ("spy_departures", "スパイ離脱/配役"),
            }[variant]
            print(f"  {description} {_show(data[metric])}")
        paired = result["paired"]
        print(f"ペア比較　初回投票先の変化 {_show(paired['first_vote_changes'])}"
              f"　陣営結果の変化 {_show(paired['side_flips'])}"
              f"　個人勝者の変化 {_show(paired['winners_flips'])}")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1, help="各村のシード数（1シード2局）")
    parser.add_argument("--seed", type=int, default=31, help="開始シード")
    parser.add_argument("--samples", type=int, default=8, help="候補ごとの初回試行数")
    parser.add_argument("--jobs", type=int, default=1, help="並列プロセス数")
    parser.add_argument("--variant", choices=list("ABCF"), help="指定した村のみ実行")
    parser.add_argument("--json", type=Path, help="集計と全配役を含む終局後の記録の保存先")
    args = parser.parse_args()
    if min(args.games, args.samples, args.jobs) < 1:
        parser.error("--games、--samples、--jobs は1以上を指定してください")
    report = run(args.variant or "ABCF", games=args.games, seed=args.seed,
                 samples=args.samples, jobs=args.jobs)
    print_summary(report)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
