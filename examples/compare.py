"""同一の配役・シード・試行数で実施した新旧の対戦結果を比較する。"""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from momokuri import Role, Side
from momokuri.claims import NAMES
from momokuri.roles import validate_roster


MODES = ("talk", "silent")
SIDES = {"village": "村", "wolves": "狼", "fox": "狐", "draw": "引分"}
METRICS = {
    "fox_last_wolf": "最後の狼を処刑して狐勝利",
    "fox_other": "その他の狐勝利",
    "partner_white": "囲い（仲間に○）",
    "partner_black": "身内切り（仲間に●）",
    "partner_vote": "仲間へ投票",
    "partner_execution_vote": "仲間の処刑が決まった回に仲間へ投票",
}


def _index(report: dict, mode: str) -> dict:
    config = report["config"]
    variants, start, n = config["variants"], config["seed"], config["games_per_variant"]
    if not variants or len(set(variants)) != len(variants) or n < 1:
        raise ValueError("村またはシード数が不正です")
    selected = {}
    for row in report["games"]:
        if row["mode"] not in MODES:
            raise ValueError(f"不明なモード {row['mode']}")
        if row["mode"] != mode:
            continue
        key = row["variant"], row["seed"]
        if key in selected:
            raise ValueError(f"特殊{key[0]} seed={key[1]} mode={mode} が重複しています")
        if key[0] not in variants or key[1] not in range(start, start + n):
            raise ValueError(f"特殊{key[0]} seed={key[1]} が設定の範囲外です")
        selected[key] = row
    if len(selected) != len(variants) * n:
        raise ValueError(f"mode={mode} の対局が設定数に足りません")
    return selected


def _metrics(game: dict) -> set[str]:
    """Count each event type once per game, even across repeated votes or reports."""
    wolves = {i for i, role in enumerate(game["roles"]) if role == Role.WOLF}
    flags = set()
    if game["side"] == Side.FOX:
        if not any(game["roles"][i] == Role.FOX for i in game["alive"]):
            raise ValueError(f"狐勝利に生存狐がいません seed={game['seed']}")
        last = game["ballots"][-1] if game["ballots"] else None
        if (last and last["day"] == game["day"] and last["executed"] in wolves
                and wolves.isdisjoint(game["alive"])):
            flags.add("fox_last_wolf")
        else:
            flags.add("fox_other")
    for claim in game["claims"]:
        if (claim["role"] == Role.SEER and not claim["retract"]
                and {claim["actor"], claim["target"]} == wolves):
            if claim["is_wolf"] is True:
                flags.add("partner_black")
            elif claim["is_wolf"] is False:
                flags.add("partner_white")
    for ballot in game["ballots"]:
        for voter, target in ballot["votes"]:
            if {voter, target} == wolves:
                flags.add("partner_vote")
                if target == ballot["executed"]:
                    flags.add("partner_execution_vote")
    return flags


def _summary(rows: list[dict]) -> dict:
    sides = Counter(Side(row["side"]) for row in rows)
    seeds = {name: [] for name in METRICS}
    for row in rows:
        for name in _metrics(row):
            seeds[name].append(row["seed"])
    return {
        "sides": {side: sides[side] for side in SIDES},
        **{name: {"count": len(ids), "seeds": ids} for name, ids in seeds.items()},
    }


def _role_pairs(pairs):
    """Pair personal results seat by seat. The first seat may win or return to play."""
    roles = {}
    for before, after in pairs:
        for row in (before, after):
            winners = row["winners"]
            if (not isinstance(winners, list) or len(set(winners)) != len(winners)
                    or any(type(i) is not int or not 0 <= i < 10 for i in winners)):
                raise ValueError(f"個人勝者が不正です seed={row['seed']}")
        for seat, role in enumerate(before["roles"]):
            stats = roles.setdefault(role, {"total": 0, "first": 0, "old": 0, "new": 0,
                                            "gained": [], "lost": []})
            was, now = seat in before["winners"], seat in after["winners"]
            stats["total"] += 1
            stats["first"] += seat == 0
            stats["old"] += was
            stats["new"] += now
            if was != now:
                stats["gained" if now else "lost"].append({"seed": before["seed"], "seat": seat})
    return roles


def compare(old: dict, new: dict, *, mode: str = "talk", roles: bool = False) -> dict:
    """Compare two loaded benchmark reports by variant and seed, ignoring row order."""
    if mode not in MODES:
        raise ValueError(f"不明なモード {mode}")
    samples = old["config"]["samples"]
    if samples != new["config"]["samples"] or samples < 1:
        raise ValueError("samples が異なるか不正です")
    left, right = _index(old, mode), _index(new, mode)
    if left.keys() != right.keys():
        raise ValueError(f"村・シードの組み合わせが異なります {sorted(left.keys() ^ right.keys())[:5]}")
    summary = {}
    for variant in sorted(old["config"]["variants"]):
        keys = sorted(key for key in left if key[0] == variant)
        for key in keys:
            if left[key]["roles"] != right[key]["roles"]:
                raise ValueError(f"特殊{variant} seed={key[1]} で配役が異なります")
            validate_roster(variant, tuple(map(Role, left[key]["roles"])))
        summary[variant] = {
            "games": len(keys),
            "old": _summary([left[k] for k in keys]),
            "new": _summary([right[k] for k in keys]),
            "side_flip_seeds": [k[1] for k in keys if left[k]["side"] != right[k]["side"]],
        }
        if roles:
            summary[variant]["role_pairs"] = _role_pairs((left[k], right[k]) for k in keys)
    return {"mode": mode, "samples": samples, "summary": summary}


def print_summary(report: dict) -> None:
    mode = "会話あり" if report["mode"] == "talk" else "会話なし"
    print(f"{mode}　初回試行数 {report['samples']}　旧 → 新（単位は局）")
    for variant, data in report["summary"].items():
        old, new = data["old"], data["new"]
        print(f"\n【特殊{variant}】{data['games']}組　陣営結果の変化 {len(data['side_flip_seeds'])}組")
        print("　".join(f"{label} {old['sides'][k]} → {new['sides'][k]}" for k, label in SIDES.items()))
        for key, label in METRICS.items():
            line = f"  {label}　{old[key]['count']} → {new[key]['count']}"
            if key.startswith("fox_") and (old[key]["count"] or new[key]["count"]):
                line += f"　シード {old[key]['seeds']} → {new[key]['seeds']}"
            print(line)
        if "role_pairs" in data:
            print("  個人勝利　旧 → 新 / 延べ配役数（初日席の回数を内数で表示）")
            for role, item in data["role_pairs"].items():
                print(f"    {NAMES[Role(role)]}　{item['old']} → {item['new']} / {item['total']}"
                      f"（初日{item['first']}）　勝利に変化 {len(item['gained'])}・勝利を失う {len(item['lost'])}")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path, help="旧ベンチマークJSON")
    parser.add_argument("new", type=Path, help="新ベンチマークJSON")
    parser.add_argument("--mode", choices=MODES, default="talk", help="比較するモード（既定はtalk）")
    parser.add_argument("--roles", action="store_true", help="同じ席の個人勝敗を役職ごとに比較")
    parser.add_argument("--json", type=Path, help="比較結果の保存先")
    args = parser.parse_args()
    try:
        reports = [json.loads(path.read_text(encoding="utf-8")) for path in (args.old, args.new)]
        result = compare(*reports, mode=args.mode, roles=args.roles)
        if args.json:
            args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.error(f"比較できません。{exc}")
    print_summary(result)


if __name__ == "__main__":
    main()
