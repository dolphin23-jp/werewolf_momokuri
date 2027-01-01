"""同一配役の初票と個人勝敗を比較する。終局後専用。"""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from examples.compare import compare, _index


def opening(row):
    """Use a single matched ballot per game. No later survival selection."""
    first = row["ballots"][0]
    if (first["day"], first["round"]) != (2, 1):
        raise ValueError("最初の開票がありません")
    votes = dict(first["votes"])
    wolves = {i for i, role in enumerate(row["roles"]) if role == "wolf"}
    if not wolves.issubset(votes):
        raise ValueError("初票の狼が不足しています")
    destinations = {votes[i] for i in wolves} - wolves
    signals = {"wolves_together": len({votes[i] for i in wolves}) == 1,
               "wolf_on_wolf": any(votes[i] in wolves for i in wolves)}
    for helper in ("madman", "spy"):
        if helper not in row["roles"]:
            continue
        seat = row["roles"].index(helper)
        if seat not in votes:
            continue
        signals[helper + "_with_pack"] = votes[seat] in destinations
        signals[helper + "_on_wolf"] = votes[seat] in wolves
    return signals


def analyze(old, new, mode="talk"):
    result = compare(old, new, mode=mode, roles=True)
    old_rows, new_rows = _index(old, mode), _index(new, mode)
    rates = {}
    for variant, seed in sorted(old_rows):
        a, b = (opening(rows[variant, seed]) for rows in (old_rows, new_rows))
        if a.keys() != b.keys():
            raise ValueError("初票の参加者が一致しません")
        for metric in a:
            item = rates.setdefault(metric, Counter())
            item["pairs"] += 1
            item["old"] += a[metric]
            item["new"] += b[metric]
            item["gained"] += b[metric] and not a[metric]
            item["lost"] += a[metric] and not b[metric]
    result["opening"] = rates
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--mode", choices=["silent", "talk"], default="talk")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = analyze(*(json.loads(p.read_text(encoding="utf8")) for p in (args.old, args.new)), args.mode)
    for key, row in result["opening"].items():
        print(f"{key:22} {row['old']} → {row['new']} / {row['pairs']} 組")
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
