"""Seat-local margins and public counterplay. No access to Game or actual roles."""
from dataclasses import dataclass
from math import log2

from ._constraints import among, counts
from .claims import records
from .outcome import Side, winning_side
from .roles import Role as R


@dataclass(frozen=True)
class Margin:
    win: float
    loss: float
    overnight: float
    miss: float
    power: float

    @property
    def danger(self):
        # Stress case: an attack removes one human. Not an attack probability.
        return self.loss + self.overnight


class Horizon:
    """Partition the existing posterior once. Assume no extra kills or revivals."""
    def __init__(self, belief):
        self.b = belief
        idx, alive = belief._index, belief.alive
        fox = among(idx, alive, R.FOX)
        self.bins = []
        self.tight = 0.
        self.slots = {}
        self.next_day = {}
        self.rows = {}
        for w, group in enumerate(counts(idx, alive, R.WOLF)):
            for f, mask in ((0, group & ~fox), (1, group & fox)):
                mask &= belief._possible
                if not mask:
                    continue
                slots = max(0, (len(alive)-f-1)//2)
                mass = belief._mass(mask)
                self.slots[slots] = self.slots.get(slots, 0.) + mass
                if slots <= w:
                    self.tight += mass
                self.bins.append((w, f, mask, slots <= w))
        for t in sorted(alive):
            wolf, fox = idx.mask(t, R.WOLF), idx.mask(t, R.FOX)
            win = loss = overnight = miss = ongoing = 0
            for w, f, mask, tight in self.bins:
                for dw, df, role in ((1, 0, wolf), (0, 1, fox), (0, 0, ~(wolf | fox))):
                    worlds = mask & role
                    if not worlds:
                        continue
                    side = winning_side(len(alive)-1, w-dw, f-df)
                    if side == Side.VILLAGE:
                        win |= worlds
                    elif side:
                        loss |= worlds
                    elif winning_side(len(alive)-2, w-dw, f-df):
                        overnight |= worlds
                    else:
                        ongoing |= worlds
                    if tight and not dw and not df:
                        miss |= worlds
            self.next_day[t] = ongoing
            power = sum(belief.probability({t: r}) for r in (R.SEER, R.MEDIUM, R.HUNTER, R.MAGICIAN))
            self.rows[t] = Margin(*map(belief._mass, (win, loss, overnight, miss)), power)

    def information(self, target, reader, role, probe, *, raid=False):
        """Expected bits in worlds that reach another ballot. Raid is an upper
        bound: a surviving hunter might protect the reader, never guaranteed."""
        b = self.b
        if target == reader or (role is R.SEER and target == probe):
            return 0.
        story = dict(b._support).get(reader, b._index.mask(reader, role))
        mask = self.next_day[target] & story & b._index.mask(reader, role)
        if raid:
            mask &= among(b._index, b.alive - {target, reader}, R.HUNTER)
        total = b._mass(mask)
        if not total:
            return 0.
        p = b._mass(mask & b._index.mask(probe, R.WOLF))/total
        return total*(-p*log2(p)-(1-p)*log2(1-p)) if 0 < p < 1 else 0.


def exposure(view, a):
    """Only publicly named readers can be singled out in discussion."""
    if a.kind == "inspect":
        return [a.witness]
    if a.kind == "verify":
        return [i for i, cs in records(view.events).items()
                if i in view.alive - {a.target} and cs[-1].role == R.MEDIUM]
    return []


def motives(speaker, a, belief):
    """Relative support for two incompatible wolf motives, not P(intent)."""
    if speaker in (a.target, a.alternative):
        return None
    rescue = belief.probability({speaker: R.WOLF, a.alternative: R.WOLF})
    sacrifice = belief.probability({speaker: R.WOLF, a.target: R.WOLF})
    if max(rescue, sacrifice) <= 0:
        return None
    return rescue, sacrifice


@dataclass(frozen=True)
class Reply:
    """A first-night policy chosen from public evidence, before hidden cards."""
    readers: tuple
    reports: tuple
    deny: bool = False
    watched: tuple = ()
    counter: bool = False

    @classmethod
    def public(cls, view):
        stories = records(view.events)
        reports = tuple((i, c.target, c.is_wolf) for i, cs in stories.items()
                        for c in cs if c.role is R.SEER and c.is_wolf is not None)
        readers = tuple((i, cs[-1].role) for i, cs in stories.items()
                        if i in view.alive and cs[-1].role in (R.SEER, R.MEDIUM))
        return cls(readers, reports)

    def raid(self, executed, targets, rng):
        if self.watched:
            exposed = targets.intersection(self.watched)
            if self.counter:
                targets = targets - exposed or targets
            elif exposed:
                return rng.choice(sorted(exposed))
        check = any(t == executed for _, t, _ in self.reports)
        preferred = R.MEDIUM if check else R.SEER
        pool = [i for i, r in self.readers if r == preferred and i in targets]
        pool = pool or [i for i, _ in self.readers if i in targets]
        return rng.choice(pool) if pool else None

    def disputed(self, executed, alive, roles, rng):
        # Everyone hears the same answers. A fake medium can mirror or
        # contradict public testimony, never look up the victim's card.
        claims = [(i, sign) for i, t, sign in self.reports if t == executed and i in alive]
        if not claims:
            return set()
        signs = set()
        for i, r in self.readers:
            if r != R.MEDIUM or i not in alive:
                continue
            if roles[i] == R.MEDIUM:
                signs.add(roles[executed] == R.WOLF)
            else:
                signs.add(bool(rng.getrandbits(1)))
        if len(signs) != 1:
            return set()
        return {i for i, sign in claims if sign not in signs}
