"""Exact small games for evaluating strategy hypotheses. No hidden cards in policies."""

import argparse
from collections import Counter
from itertools import combinations, permutations, product
import json
from pathlib import Path

from momokuri.roles import Role, _roster


def disclosure(n, wolves=2):
    # Seer protected; wolves know their allies. A public subset includes the
    # uniformly chosen scan. Group by the actual information available at raid.
    seats = range(n)
    results = {}
    for size in range(1, n + 1):
        total = lost = 0
        for pack in combinations(seats, wolves):
            victims = set(seats) - set(pack)
            for message in combinations(seats, size):
                hits = Counter(t for t in message if t in victims)
                # Each member of the message is equally likely to be scanned.
                lost += max((hits[v] for v in victims), default=0)
                total += size
        results[size] = 1 - lost / total
    return results


def order(n):
    # A false claimant must commit to the identity of the informed partner's
    # counterpart. Count successful guesses across indistinguishable worlds.
    result = {}
    for actions in permutations(("name", "reveal")):
        buckets = {}
        for noble in range(n):
            visible = noble if actions.index("reveal") < actions.index("name") else None
            buckets.setdefault(visible, Counter())[noble] += 1
        result["/".join(actions)] = sum(max(c.values()) for c in buckets.values()) / n
    return result


def evaluate(plan, fake):
    # B after a villager dies. Nonclaimants are exchangeable. Night attack is
    # uniform among living non-wolves outside the two claims, with substitution.
    deck = list(_roster("B", False))
    deck.remove(Role.VILLAGER)
    deck.remove(Role.MEDIUM)
    deck.remove(fake)
    stats = Counter()

    def visit(live, step, p):
        if step == 4 or not any(r == Role.WOLF for _, r in live):
            hostile = sum(r in (Role.WOLF, Role.MADMAN) for i, r in live)
            stats["pp_or_worse"] += p * (2 * hostile > len(live))
            stats["seer_survives"] += p * any(r == Role.SEER for i, r in live)
            stats["wolves_left"] += p * sum(r == Role.WOLF for i, r in live)
            stats["mass"] += p
            return
        if step % 2:
            options = [(i, r) for i, r in live if i >= 2 and r != Role.WOLF]
        else:
            options = [
                (i, r) for i, r in live if (i < 2) == (plan[step // 2] == "claim")
            ]
        for t, r in options:
            if step % 2 and r == Role.NOBLE:
                t = next((i for i, k in live if k == Role.SLAVE), t)
            visit([(i, k) for i, k in live if i != t], step + 1, p / len(options))

    visit(list(enumerate([Role.MEDIUM, fake, *deck])), 0, 1.0)
    assert abs(stats.pop("mass") - 1) < 1e-9
    return {k: round(v, 6) for k, v in stats.items()}


def worlds(capacity, claims, readings, assume=()):
    """Truthful role holders report accurately. Other sources may say either color.
    Unclaimed slots are allowed; the target is distinct from all sources.
    """
    ids = sorted(claims)
    for flags in product((False, True), repeat=len(ids)):
        true = {i for i, x in zip(ids, flags) if x}
        if not set(assume) <= true or Counter(claims[i] for i in true) - Counter(
            capacity
        ):
            continue
        for wolf in (False, True):
            if all(i not in readings or readings[i] == wolf for i in true):
                yield sorted(true), wolf


def run(extra=None):
    plans = {",".join(p): p for p in product(("claim", "other"), repeat=2)}
    sources = {k: "enumerated" for k in plans}
    for item in extra or []:
        key = item["id"]
        if (
            not isinstance(key, str)
            or not key
            or key in plans
            or item["source"] not in ("human", "llm")
        ):
            raise ValueError("invalid provenance")
        if tuple(item["actions"]) not in tuple(plans.values()):
            raise ValueError("unsupported plan")
        plans[key] = tuple(item["actions"])
        sources[key] = item["source"]
    claims = {"self": "seer", "rival": "seer", "reader": "medium"}
    readings = {"rival": False, "reader": True}
    return dict(
        retained={n: disclosure(n) for n in (5, 7)},
        successful_imitation={n: order(n) for n in (3, 6)},
        plans={
            k: dict(
                source=sources[k],
                **{f.value: evaluate(p, f) for f in (Role.WOLF, Role.MADMAN)},
            )
            for k, p in plans.items()
        },
        compatible={
            n: {
                "/".join(a) or "public": list(
                    worlds({"seer": n, "medium": 1}, claims, readings, a)
                )
                for a in (
                    (),
                    ("self",),
                    ("self", "rival"),
                    ("reader",),
                    ("reader", "rival"),
                )
            }
            for n in (1, 2)
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            run(json.loads(args.external.read_text()) if args.external else None),
            indent=2,
        )
    )
