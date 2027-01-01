"""Counter the FO protocol using only shared rules, public claims and pack identity."""
from functools import lru_cache
from itertools import product
from random import Random

from .adaptation import choose_pair, trends
from ._council import active, council, public_view, _worlds
from ._policy import policy
from .discovery import TOWN, opening_search
from .roles import Role as R
from .version import research


@lru_cache(maxsize=64)
def cover_scores(weights):
    """Evaluate each ordered pair against all four possible helper declarations."""
    responses = {r.excess: r for r in opening_search()[0].responses}
    scores = []
    for pair in product(TOWN, repeat=2):
        values = []
        for helper in TOWN:
            excess = tuple((pair + (helper,)).count(r) for r in TOWN)
            shape = responses[excess]
            # Denying a known seer or two known hunters limits safe coordination.
            disruption = int(R.SEER in pair + (helper,)) + 2*int(R.HUNTER in pair + (helper,))
            values.append(weights.ambiguity * shape.pairs + weights.disrupt * disruption)
        scores.append((min(values), sum(values), pair))
    return tuple(sorted(scores, reverse=True))


def counter_cover(view, seed):
    mode = policy.get()
    if not mode or not mode.pack or view.day != 2 or not active(view):
        return None
    pack = sorted(i for i, r in view.known_roles if r is R.WOLF)
    if len(pack) != 2 or view.seat not in pack or view.participant in pack:
        return None
    ranked = cover_scores(mode.pack)
    model = trends.get()
    if model and model.adapt_pack:
        return choose_pair(ranked, model, seed, pack)[pack.index(view.seat)]
    best = [pair for worst, total, pair in ranked if (worst, total) == ranked[0][:2]]
    pair = Random(f"counter:{seed}:{pack}").choice(best)
    return pair[pack.index(view.seat)]


def raid(view):
    mode = policy.get()
    if not mode or not mode.pack or not active(view):
        return None
    pack = frozenset(i for i, r in view.known_roles if r is R.WOLF)
    if view.seat not in pack or view.participant in pack:
        return None
    plan = council(view)
    if not plan:
        return None
    return _raid(public_view(view), pack, plan.guards, mode, trends.get(), research.get())


@lru_cache(maxsize=64)
def _raid(public, pack, guards, mode, model, explore):
    # Both wolves see the same board. Never consult actual protection orders.
    possible = [w for w in _worlds(public) if all(w[i] is R.WOLF for i in pack)]
    if not possible:
        return None
    weights = mode.pack
    def value(t):
        score = covered = 0
        for w in possible:
            if any(j == t and w[i] is R.HUNTER for i, j in guards):
                covered += 1
                continue
            score += {R.SEER: weights.oracle, R.HUNTER: weights.hunter,
                      R.MEDIUM: 2, R.VILLAGER: 1, R.SPY: -2, R.MADMAN: -2, R.FOX: -3}[w[t]]
        return score, -covered
    targets = sorted(public.alive - pack - {0})
    if not targets:
        return None
    t = max(targets, key=value)
    return t, -value(t)[1], len(possible), len(targets)
