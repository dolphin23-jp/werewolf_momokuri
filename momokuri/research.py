"""Bounded public policies. One common order per observation, across all hidden deals."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import product

from .night import Rules, casualties
from .outcome import Side, winning_side
from .roles import Role as R, validate_roster


@dataclass(frozen=True)
class Order:
    vote: int | None
    guards: tuple = ()
    scans: tuple = ()
    revive: int | None = None


@dataclass(frozen=True)
class Observation:
    alive: frozenset
    readings: tuple


@dataclass(frozen=True)
class Result:
    order: Order
    covered: frozenset  # deal indices won against every reply by this one policy
    total: int
    votes: int         # deals with a strict village majority for this first vote
    danger: int        # deals admitting an immediate non-village terminal outcome
    worst: int         # most living wolf sets left in an ongoing public branch
    responses: int
    tried: int
    branches: tuple    # (observable morning, continuation), never keyed by true deal
    witness: tuple | None
    ballots: int

    @property
    def proven(self):
        return len(self.covered) == self.total


def side(w, live):
    return winning_side(len(live), sum(w[i] is R.WOLF for i in live),
                        sum(w[i] is R.FOX for i in live))


def majority(w, live, target):
    # Neither the bat nor a slave with a separate objective is a guaranteed vote.
    loyal = (R.VILLAGER, R.HUNTER, R.SEER, R.MEDIUM, R.MAGICIAN, R.NOBLE)
    return 2*sum(w[i] in loyal for i in live - {target}) > len(live)


def replies(w, dusk, day, order, trusted, rules):
    """Every legal attack, spy choice and positive-probability revival outcome.

    Only surviving, previously confirmed sources can distinguish otherwise
    identical mornings. A spy's exit is indistinguishable from a death.
    """
    scans = tuple((i, t) for i, t in order.scans if w[i] is R.SEER)
    guards = tuple((i, t) for i, t in order.guards if w[i] is R.HUNTER)
    spy = next((i for i in dusk if w[i] is R.SPY), None)
    revivals = (None,)
    t = order.revive
    if t is not None and day >= 3 and any(w[i] is R.MAGICIAN for i in dusk):
        rate = rules.first_revival_rate if t == 0 else rules.revival_rate
        revivals = ((None,) if rate < 1 else ()) + ((t,) if rate > 0 else ())
    readings = [(i, t, w[t] is R.WOLF) for i, t in scans if i in trusted]
    if order.vote is not None:
        readings.extend((i, order.vote, w[order.vote] is R.WOLF)
                        for i in sorted(trusted) if w[i] is R.MEDIUM)
    for attack in sorted(dusk):
        if w[attack] is R.WOLF:
            continue
        for depart in ((False, True) if spy is not None else (False,)):
            deaths, left = casualties(w, dusk, scans, guards, attack, spy, depart, rules)
            survivors = dusk.difference(deaths) - {left}
            visible = tuple(r for r in readings if r[0] in survivors)
            for revived in revivals:
                alive = survivors if revived is None else survivors | {revived}
                yield (attack, depart, revived), Observation(alive, visible)


def _orders(ws, dusk, day, vote, rules, width):
    """Generate coordinated candidate orders, not the Cartesian product of all seats."""
    seats = sorted(dusk)
    def possible(role):
        return [i for i in seats if any(w[i] is role for w in ws)]
    hunters, seers = possible(R.HUNTER), possible(R.SEER)
    fox = next((i for i in seats if all(w[i] is R.FOX for w in ws)), None)
    threats = {i: sum(w[i] is R.WOLF for w in ws) for i in seats}
    def targets(i):
        return sorted(dusk-{i}, key=lambda t: (
            t == fox, abs(len(ws)-2*threats[t]), -threats[t], t))
    # Rotate the fox test among seers, or give different candidates distinct
    # inspections. A dead / absent true seer never performs a fake order.
    scans = [()]
    if seers:
        scans = []
        for k in range(max(len(seers), min(width, len(seats)-1))):
            scans.append(tuple((i, fox if fox is not None and j == k else
                                targets(i)[(j+k) % max(1, len(seats)-1-int(fox is not None))])
                               for j, i in enumerate(seers)))
    guards = [()]
    if hunters:
        guards = []
        if len(hunters) > 1:
            guards.append(tuple(zip(hunters, hunters[1:]+hunters[:1])))
        for t in seers + possible(R.MEDIUM) + possible(R.MAGICIAN) + seats:
            if t not in hunters and t != fox:
                guards.append(tuple((i, t) for i in hunters))
        for k in range(len(seers)):
            guards.append(tuple((i, seers[(k+j) % len(seers)]) for j, i in enumerate(hunters)))
        guards = [g for g in dict.fromkeys(guards) if all(i != t for i, t in g)][:width]
    revivals = [None]
    if day >= 3 and possible(R.MAGICIAN) and len(dusk) < 10:
        revivals = ([None] if rules.allow_skip_revival else []) + sorted(set(range(10))-dusk)
    for g, s, t in product(guards, dict.fromkeys(scans), revivals):
        yield Order(vote, g, s, t)


def study(variant, worlds, alive, *, day=2, rules=Rules(), depth=2, width=3,
          beam=1, budget=120, preferred=(), night=False):
    """Rank a shortlist, then back up worst replies for each possible initial deal.

    depth counts ballots, budget counts expanded public positions. The policy
    may be incomplete. A missing continuation never counts as a win.
    """
    worlds = tuple(worlds)
    alive = frozenset(alive)
    for w in worlds:
        validate_roster(variant, w)
    if (not worlds or not alive <= set(range(10)) or min(depth, width, beam, budget) < 1
            or day < 2 or any(side(w, alive) for w in worlds)):
        raise ValueError("expected ongoing positions after the first dawn and positive limits")
    room = budget

    @lru_cache(maxsize=8192)
    def status(j, live):
        return side(worlds[j], live)

    @lru_cache(maxsize=4096)
    def solve(ids, live, today, left, dark):
        nonlocal room
        ws = [worlds[j] for j in ids]
        def weight(i):
            return sum(4*(w[i] is R.WOLF) + 2*(w[i] is R.FOX)
                       + (w[i] in (R.SPY, R.MADMAN)) for w in ws)
        ranked = sorted(live, key=lambda i: (-weight(i), i))
        candidates = [i for i in ranked if weight(i)]
        if dark:
            candidates = [None]
        elif today == day and preferred:
            candidates = list(dict.fromkeys([i for i in preferred if i in candidates] + candidates))
        if left == 1 and not dark:
            # Last ballot: choose once for the whole information set.
            def final(i):
                return frozenset(j for j in ids if status(j, live-{i}) is Side.VILLAGE
                                 and majority(worlds[j], live, i))
            won, i = max(((final(i), i) for i in candidates), key=lambda x: len(x[0]))
            return Result(Order(i), won, len(ids), sum(majority(w, live, i) for w in ws),
                          sum(status(j, live-{i}) in (Side.FOX, Side.WOLVES) for j in ids),
                          0, 0, len(candidates), (), None, 1)
        if room <= 0:
            return None
        room -= 1
        options = []
        for i in candidates[:width]:
            dusk = live-{i}
            votes = {j for j in ids if dark or majority(worlds[j], live, i)}
            winners = {j for j in ids if status(j, dusk) is Side.VILLAGE}
            ongoing = [j for j in ids if status(j, dusk) is None]
            lost = set(ids) - winners - set(ongoing)
            current = [worlds[j] for j in ongoing]
            trusted = {t for t in dusk if current and
                       all(w[t] is current[0][t] for w in current)}
            orders = _orders(current, dusk, today, i, rules, width) if current else [Order(i)]
            for order in orders:
                groups = defaultdict(set)
                bad = dict.fromkeys(sorted(lost), (None, None))
                paths = {}
                exposed = set()
                count = 0
                for j in ongoing:
                    for action, obs in replies(worlds[j], dusk, today, order, trusted, rules):
                        count += 1
                        result = status(j, obs.alive)
                        if result is None:
                            groups[obs].add(j)
                            if any(worlds[j][t] is R.FOX for t in obs.alive):
                                exposed.add(j)
                            paths.setdefault((obs, j), action)
                        elif result is not Side.VILLAGE:
                            bad.setdefault(j, (action, obs))
                worst = max((len({tuple(t for t in sorted(o.alive) if worlds[j][t] is R.WOLF)
                                  for j in js}) for o, js in groups.items()), default=0)
                # An early loss is irreversible. Break ties by information left
                # to the enemy, then by the risk of leaving a fox alive.
                rank = (-len(bad), len(winners), -worst,
                        -max(map(len, groups.values()), default=0), -len(exposed))
                options.append((rank, order, votes, bad, groups, paths, count))
        options.sort(key=lambda row: row[0], reverse=True)
        best = None
        for rank, order, votes, bad, groups, paths, count in options[:beam]:
            failed = dict(bad)
            branches = []
            distance = int(not dark)
            for obs, subset in groups.items():
                child = solve(tuple(sorted(subset)), obs.alive, today+1, left-int(not dark), False)
                branches.append((obs, child))
                if child:
                    distance = max(distance, int(not dark)+child.ballots)
                for j in sorted(subset):
                    if not child or j not in child.covered:
                        failed.setdefault(j, (paths[obs, j], obs))
            covered = frozenset(votes - failed.keys())
            witness = next(((j, *failed[j]) for j in sorted(failed) if j in votes), None)
            row = Result(order, covered, len(ids), len(votes), len(bad), -rank[2],
                         count, len(options), tuple(branches), witness, distance)
            if best is None or len(covered) > len(best.covered):
                best = row
            if row.proven:
                break
        return best

    try:
        return solve(tuple(range(len(worlds))), alive, day, depth, night)
    finally:
        solve.cache_clear()
        status.cache_clear()
