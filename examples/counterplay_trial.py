"""Compare normal-only vs paired ballot rankings on the same public opening."""
from collections import Counter

from momokuri.events import Phase
from momokuri.record import Record
from momokuri.strategy import Move


def sample(variant, seed):
    r = Record(variant=variant, human=None, seed=seed, samples=2)
    s = r.session
    r.act(dict(type="step"))
    while s.game.phase == Phase.DAY:
        r.act(dict(type="end_day" if s._done else "step"))
    if s.game.phase != Phase.VOTING:
        raise ValueError("Expected a first ballot")
    r.act(dict(type="step"))
    stats = Counter()
    for d in s._decisions:
        if d["kind"] != Move.VOTE or d["round"] != 1:
            continue
        stats["voters"] += 1
        h = d.get("revision", {}).get("horizon")
        if not h or "normal" not in h:
            continue
        stats["compared"] += 1
        if h["normal"] != d["target"]:
            stats["changed"] += 1
            by_seat = {x["target"]: x for x in h["rows"]}
            a, b = by_seat[h["normal"]], by_seat[d["target"]]
            if a["normal"] == b["normal"] and a["denial"] < b["denial"]:
                stats["equal_baseline"] += 1
    return stats


if __name__ == "__main__":
    for variant in "ABCF":
        print(variant, sum((sample(variant, seed) for seed in range(4)), Counter()), flush=True)
