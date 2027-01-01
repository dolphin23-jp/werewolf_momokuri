"""Bounded public-information AND/OR search after the fox is gone in F.

One move per observation, never one move per hidden deal. A certificate is
sufficient only under the council assumptions. Failure means unknown.
"""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from .discovery import TOWN
from .roles import Role as R


@dataclass(frozen=True)
class Line:
    target: int | None
    scan: tuple[int, int] | None = None
    guards: tuple[tuple[int, int], ...] = ()
    ballots: int = 0
    branches: int = 0


def losses(w, live, guards):
    """All observable departures for one night, including a simultaneous spy exit."""
    protected = {t for i, t in guards if w[i] is R.HUNTER}
    spy = frozenset(i for i in live if w[i] is R.SPY)
    for t in sorted(live):
        if w[t] is R.WOLF:
            continue
        gone = frozenset() if t in protected else frozenset({t})
        yield gone
        if spy:
            yield gone | spy


def _orders(worlds, live, seer):
    hunters = sorted(i for i in live if any(w[i] is R.HUNTER for w in worlds))
    if seer is not None and hunters:
        yield tuple((i, seer) for i in hunters)
    if len(hunters) > 1:
        yield tuple(zip(hunters, hunters[1:] + hunters[:1]))
    elif len(hunters) == 1 and seer is None:
        i = hunters[0]
        for t in sorted(live - {i}):
            yield ((i, t),)
    elif not hunters:
        yield ()


def _scans(worlds, live, seer):
    if seer is not None:
        counts = {i: sum(w[i] is R.WOLF for w in worlds) for i in sorted(live - {seer})}
        for i in sorted(counts, key=lambda j: abs(len(worlds)-2*counts[j])):
            if 0 < counts[i] < len(worlds):
                yield seer, i
    yield None


def observations(worlds, live, guards, scan):
    """Do not split branches on unpublished readings, victim causes or attack orders."""
    groups = defaultdict(set)
    for w in worlds:
        for gone in losses(w, live, guards):
            reading = None
            if scan and scan[0] not in gone:
                reading = w[scan[1]] is R.WOLF
            groups[live - gone, reading].add(w)
    return groups


class _Limit(Exception):
    pass


@lru_cache(maxsize=256)
def finish(worlds, live, *, night=False, depth=3, budget=1500):
    """Seek a line for up to three ballots. Budget exhaustion cannot certify a win."""
    if not worlds or 0 in live or len(live) > 7 or len(worlds) > 64:
        return None
    remaining = budget

    def charge():
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise _Limit

    @lru_cache(maxsize=256)
    def day(ws, seats, left):
        charge()
        if left <= 0 or any(2*sum(w[i] in TOWN for i in seats) <= len(seats) for w in ws):
            return None
        scores = {i: sum(3 if w[i] is R.WOLF else int(w[i] not in TOWN) for w in ws)
                  for i in sorted(seats)}
        for t in sorted(scores, key=lambda i: -scores[i]):
            dusk = seats - {t}
            # A nominated town player cannot vote for themself.
            if not scores[t] or any(2*sum(w[i] in TOWN for i in dusk) <= len(seats) for w in ws):
                continue
            ongoing = frozenset(w for w in ws if any(w[i] is R.WOLF for i in dusk))
            if not ongoing:
                return Line(t, ballots=1)
            if left > 1:
                line = dark(ongoing, dusk, left-1)
                if line:
                    return Line(t, line.scan, line.guards, line.ballots+1, line.branches)
        return None

    @lru_cache(maxsize=256)
    def dark(ws, seats, left):
        charge()
        seer = next((i for i in sorted(seats) if all(w[i] is R.SEER for w in ws)), None)
        for guards in _orders(ws, seats, seer):
            for scan in _scans(ws, seats, seer):
                charge()
                groups = observations(ws, seats, guards, scan)
                distance = 0
                # Fix branch order across salted hashes, processes and browser replays.
                for survivors, reading in sorted(groups, key=lambda k: (sorted(k[0]), str(k[1]))):
                    possible = groups[survivors, reading]
                    line = day(frozenset(possible), survivors, left)
                    if line is None:
                        break
                    distance = max(distance, line.ballots)
                else:
                    if groups:
                        return Line(None, scan, guards, distance, len(groups))
        return None

    try:
        for horizon in range(1, depth+1):
            line = (dark if night else day)(frozenset(worlds), live, horizon)
            if line:
                return line
        return None
    except _Limit:
        return None
    finally:
        day.cache_clear()
        dark.cache_clear()
