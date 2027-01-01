"""Anonymous inter-game signals for the F opening. No live or hidden seat data."""
from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from random import Random

from .claims import NAMES, records
from .discovery import TOWN
from .roles import Role as R

WINDOW = 16
# Two wolf declarations, village plurality target, first later public reading,
# and the winning faction. Missing observations are represented by None.
@dataclass(frozen=True)
class Trends:
    rows: tuple = ()
    adapt_pack: bool = True
    adapt_village: bool = True


trends = ContextVar("phase34", default=None)


def validate(rows):
    if not isinstance(rows, list) or len(rows) > WINDOW:
        raise ValueError("戦術履歴の件数が不正です。")
    clean = []
    for row in rows:
        if (not isinstance(row, list) or len(row) != 5 or row[0] not in TOWN or row[1] not in TOWN
                or row[0] > row[1] or any(r is not None and r not in TOWN for r in row[2:4])
                or row[4] not in ("village", "wolves", "fox", "draw")):
            raise ValueError("戦術履歴の形式が不正です。")
        clean.append(tuple(row))
    return tuple(clean)


def observe(state):
    """Extract a single anonymous example only after the game has actually ended."""
    if state["variant"] != "F" or not state["outcome"] or state["roles"][0] != R.FOX:
        return None
    roles = state["roles"]
    claims = {}
    for e in state["events"]:
        if e["type"] == "dawn" and e["day"] == 2 and 0 in e["missing"]:
            return None
        if e["type"] == "ballot":
            if e["day"] != 2 or e["round"] != 1:
                return None
            break
        c = e.get("claim")
        if c and e["actor"]:
            claims[e["actor"]] = None if c.get("retract") else c["role"]
    else:
        return None
    if len(claims) != 9 or any(r not in TOWN for r in claims.values()):
        return None
    pair = sorted(claims[i] for i, r in enumerate(roles) if r == R.WOLF)
    votes = Counter(t for i, t in e["votes"] if roles[i] in TOWN)
    leaders = [t for t in votes if votes[t] == max(votes.values())]
    voted = claims.get(leaders[0]) if len(leaders) == 1 else None
    scan = next((claims[c["target"]] for e in state["events"]
                 if (c := e.get("claim")) and c["role"] == R.SEER and c["night"]
                 and c["night"] > 1 and c["target"] and roles[e["actor"]] == R.SEER), None)
    return (*pair, voted, scan, state["outcome"]["side"])

# Sufficient statistics of the 38 Phase 33 FO games. No seats or seeds.
# The reference contributes four games at first and expires after WINDOW games.
REFERENCE = (
    {("hunter", "villager"): 38},
    {"villager": 21, "medium": 11, "hunter": 3, "seer": 3},
    {"villager": 13, "hunter": 10, "medium": 2},
    {("hunter", "villager"): 29},
)


def summarize(rows):
    pairs, votes, scans, defeats = Counter(), Counter(), Counter(), Counter()
    for a, b, vote, scan, winner in rows:
        pairs[a, b] += 1
        if vote:
            votes[vote] += 1
        if scan:
            scans[scan] += 1
        if winner != "wolves":
            defeats[a, b] += 1
    return pairs, votes, scans, defeats


@lru_cache(maxsize=128)
def _counts(rows):
    combined = []
    for ref, local in zip(REFERENCE, summarize(rows)):
        # Units of 1/152 game keep all decisions integer-valued.
        total = Counter({k: v*(WINDOW-len(rows)) for k, v in ref.items()})
        total.update({k: v*152 for k, v in local.items()})
        combined.append(total)
    return combined


def _pair(a, b):
    return tuple(sorted((a, b)))


def weighted(worlds, events, model):
    """A strictly positive soft preference. Never discard a legal world."""
    pairs = _counts(model.rows)[0]
    total = sum(pairs.values())
    ledger = records(events)
    labels = {i: cs[0].role for i, cs in ledger.items()}
    weights = []
    for w in worlds:
        pair = _pair(*(labels[i] for i, r in enumerate(w) if r is R.WOLF))
        weights.append(1 + (7 * pairs[pair] + total//2)//total)
    return tuple(weights)


def scan_order(worlds, masses, seats):
    """Prefer readings that most evenly split the weighted hypotheses."""
    if 0 in seats:
        return None
    seer = next((i for i in sorted(seats) if all(w[i] is R.SEER for w in worlds)), None)
    if seer is None:
        return None
    total = sum(masses)
    tests = {}
    for t in sorted(seats - {seer}):
        black = sum(m for w, m in zip(worlds, masses) if w[t] is R.WOLF)
        if 0 < black < total:
            tests[t] = black*(total-black)
    return (seer, max(tests, key=tests.get)) if tests else None


@lru_cache(maxsize=128)
def distribution(ranked, model):
    """Discount frequently targeted claim groups and repeated losing pairs.

    Equal weights for both assignments of a pair. Keep alternatives in the
    mix so that a single deterministic counter is harder to exploit.
    """
    pairs, votes, scans, defeats = _counts(model.rows)
    total = sum(pairs.values())
    scores = {}
    for worst, pooled, (a, b) in ranked:
        key = _pair(a, b)
        if key in scores:
            continue
        danger = sum(8*votes[r] + 6*scans[r] for r in key)
        penalty = (danger + 4*defeats[key] + total//2)//total
        scores[key] = worst + pooled//20 - penalty
    high = max(scores.values())
    # Integer tickets, halved with each three points of disadvantage.
    return tuple(sorted(((pair, 128 >> min(7, (high-score)//3)) for pair, score in scores.items()),
                        key=lambda x: (-x[1], x[0])))


def choose_pair(ranked, model, seed, pack):
    rng = Random(f"mix:{seed}:{pack}")
    options = distribution(ranked, model)
    pick = rng.randrange(sum(weight for _, weight in options))
    for pair, weight in options:
        if pick < weight:
            return pair if rng.randrange(2) else pair[::-1]
        pick -= weight
    raise AssertionError("empty cover distribution")


def describe(model):
    pairs, votes, scans, _ = _counts(model.rows)
    top = max(sorted(pairs), key=pairs.get)
    return dict(local=len(model.rows), reference=(WINDOW-len(model.rows))/4,
                common=top, vote=max(sorted(TOWN), key=votes.__getitem__) if sum(votes.values()) else None,
                scan=max(sorted(TOWN), key=scans.__getitem__) if sum(scans.values()) else None)


def explanation(model):
    a, b = describe(model)["common"]
    return f"過去に多い狼の騙りは{NAMES[a]}と{NAMES[b]}。"
