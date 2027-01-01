"""Search public disclosure protocols before any seat has announced a role.

The adversary chooses how to distribute its claims. Seats in a group are
exchangeable. A group may pool several roles, including all of them (silence).
No deal, seed, private action or preferred protocol is an input to this search.
"""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations_with_replacement
from math import comb

from .claims import NAMES
from .roles import Role, _roster

TOWN = (Role.SEER, Role.MEDIUM, Role.HUNTER, Role.VILLAGER)


def _partitions(items):
    if not items:
        yield ()
        return
    first, *rest = items
    for groups in _partitions(rest):
        yield ((first,), *groups)
        for i, group in enumerate(groups):
            yield (*groups[:i], (first, *group), *groups[i+1:])


@dataclass(frozen=True)
class Response:
    counts: tuple[int, ...]
    excess: tuple[int, ...]
    pairs: int
    cleared: int


@dataclass(frozen=True)
class Protocol:
    groups: tuple[tuple[Role, ...], ...]
    responses: tuple[Response, ...]

    @property
    def worst_pairs(self):
        return max(r.pairs for r in self.responses)

    @property
    def guaranteed_clear(self):
        return min(r.cleared for r in self.responses)

    @property
    def label(self):
        return ' / '.join('・'.join(NAMES[r] for r in group) for group in self.groups)


def _responses(sizes, wolves, helpers):
    # Count possible wolf sets by generating functions. A group with k extra
    # claims contains at most k wolves, and the other extra seats are helpers.
    indices = range(len(sizes))
    for allocation in combinations_with_replacement(indices, wolves + helpers):
        extra = tuple(allocation.count(i) for i in indices)
        counts = tuple(a + b for a, b in zip(sizes, extra))
        ways = [1] + [0] * wolves
        for n, limit in zip(counts, extra):
            ways = [sum(ways[k-j] * comb(n, j) for j in range(min(k, limit)+1))
                    for k in range(wolves+1)]
        yield Response(counts, extra, ways[wolves], sum(n for n, e in zip(counts, extra) if not e))


@lru_cache(maxsize=16)
def search(cards: tuple[Role, ...], wolves: int, helpers: int) -> tuple[Protocol, ...]:
    """Rank every partition by worst remaining wolf sets, then guaranteed clears.

    Prefer fewer distinctions in a tie. In particular, when there is no
    uncertainty there is no incentive to expose every role.
    """
    if not cards or wolves < 0 or helpers < 0:
        raise ValueError("invalid disclosure problem")
    amounts = Counter(cards)
    plans = []
    for groups in _partitions(tuple(amounts)):
        sizes = tuple(sum(amounts[r] for r in group) for group in groups)
        plans.append(Protocol(groups, tuple(_responses(sizes, wolves, helpers))))
    return tuple(sorted(plans, key=lambda p: (p.worst_pairs, -p.guaranteed_clear, len(p.groups))))


def opening_search():
    """In F, the known fox accounts for the whole first seat. Either helper
    occupies the same single non-wolf slot for the disclosure calculation."""
    deck = _roster("F", False)
    return search(tuple(r for r in TOWN for _ in range(deck.count(r))),
                  deck.count(Role.WOLF), deck.count(Role.MADMAN))


def fo_worlds(response):
    """Label seats 1..9 by CO group, then place both wolves and either helper."""
    from itertools import combinations
    labels = tuple(r for r, n in zip(TOWN, response.counts) for _ in range(n))
    for seats in combinations(range(9), 3):
        if tuple(sum(labels[i] is r for i in seats) for r in TOWN) != response.excess:
            continue
        for helper in seats:
            for role in (Role.MADMAN, Role.SPY):
                yield (Role.FOX, *(role if i == helper else Role.WOLF if i in seats else r
                                   for i, r in enumerate(labels)))
