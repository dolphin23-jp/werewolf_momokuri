"""Cheap, diverse opponents. Same Game referee; no search, prose or full inference."""
from collections import Counter
from dataclasses import dataclass
from random import Random

from momokuri.events import Action, Ballot, Claim, Phase, Speech
from momokuri.game import Game
from momokuri.public_graph import encode
from momokuri.roles import Role as R


@dataclass
class Bot:
    rng: Random
    bluff: bool
    social: float
    disclose: float
    consistency: float
    noise: float
    cover: R | None = None

    def night(self,v):
        i = v.seat
        role = dict(v.known_roles)[i]
        others = sorted(v.alive-{i})
        claims = {e.actor for e in v.events if isinstance(e,Speech) and e.claim}
        if role == R.WOLF:
            if v.day==1:
                return 0
            candidates = sorted(v.alive-set(dict(v.known_roles)))
            if self.rng.random()<.6 and claims.intersection(candidates):
                candidates = sorted(claims.intersection(candidates))
            return self.rng.choice(candidates)
        if role == R.SEER:
            seen = {a.target for a in v.private if isinstance(a,Action)}
            return self.rng.choice([j for j in others if j not in seen] or others)
        if role == R.HUNTER and v.day>=2:
            return self.rng.choice(sorted(claims.intersection(others)) or others)
        if role == R.MAGICIAN and v.day>=3 and len(v.alive)<10:
            return self.rng.choice(sorted(set(range(10))-v.alive))
        if role == R.SPY and v.day>=2:
            return self.rng.random()<.28

    def claim(self,v):
        i = v.seat
        role = dict(v.known_roles)[i]
        if role in (R.SEER,R.MEDIUM):
            actions = [a for a in v.private if isinstance(a,Action) and a.is_wolf is not None]
            if actions and (self.cover or self.rng.random()<self.disclose):
                a = actions[-1]
                self.cover = role
                return Claim(role,a.night,a.target,a.is_wolf)
        if role in (R.WOLF,R.FOX,R.MADMAN,R.SPY) and self.bluff:
            if not self.cover and self.rng.random()<self.disclose:
                self.cover = R.SEER
            if self.cover:
                return Claim(self.cover,v.day-1,self.rng.choice(sorted(v.alive-{i})),
                             self.rng.random()<.32)
        if role in (R.HUNTER,R.NOBLE,R.BAT,R.MAGICIAN) and not self.cover and self.rng.random()<.19:
            self.cover = role
            return Claim(role)

    def target(self,v):
        i = v.seat
        role = dict(v.known_roles)[i]
        allies = set(dict(v.known_roles))-{i}
        score = Counter()
        for e in v.events:
            if isinstance(e,Speech):
                if e.claim and e.claim.is_wolf is not None:
                    score[e.claim.target] += (1.8 if e.claim.is_wolf else -.7)
                if e.nomination is not None and e.day==v.day:
                    score[e.nomination] += self.consistency if e.actor==i else self.social
            elif isinstance(e,Ballot):
                for a,t in e.votes:
                    score[t] += (1.1 if e.day==v.day else .13)*self.social
        for a in v.private:
            if isinstance(a,Action) and a.is_wolf is not None:
                score[a.target] += 6 if a.is_wolf else -3
        for t in allies:
            score[t] += 2 if role==R.SLAVE else -3
        return max(sorted(v.alive-{i}),key=lambda j:score[j]+self.rng.gauss(0,self.noise))


def population(seed,style):
    rng = Random(f"population:{seed}")
    bots = []
    for i in range(10):
        social = rng.uniform(-.15,1.15) if style==0 else rng.uniform(.1,.55)
        bluff = rng.random() < (.36 if style==0 else .66)
        bots.append(Bot(Random(f"bot:{seed}:{i}"),bluff,social,rng.uniform(.4,1),
                        rng.uniform(.2,4),rng.uniform(.35,2)))
    return bots


def simulate(variant,seed,style):
    g = Game(variant,seed=seed)
    bots = population(seed,style)
    rng = Random(f"discussion:{seed}")
    samples = []
    while not g.outcome:
        ids = sorted(g.alive)
        if g.phase==Phase.NIGHT:
            orders = {r:{} for r in R}
            for i in ids:
                order = bots[i].night(g.view(i))
                if order is not None:
                    orders[g.roles[i]][i] = order
            g.resolve_night(attack=next(iter(orders[R.WOLF].values())),
                            divinations=orders[R.SEER],guards=orders[R.HUNTER],
                            revive=next(iter(orders[R.MAGICIAN].values()),None),
                            depart=any(orders[R.SPY].values()))
        elif g.phase==Phase.DAY:
            rng.shuffle(ids)
            for i in ids:
                claim = bots[i].claim(g.view(i))
                if claim:
                    g.claim(i,claim)
            rng.shuffle(ids)
            for i in ids:
                if rng.random()<(.62 if style==0 else .33):
                    t = bots[i].target(g.view(i))
                    g.nominate(i,t,"投票する" if rng.random()<.7 else "気になる")
            g.open_voting()
        else:
            if g.round==1:
                samples.append(encode(g.view()))
            choices = [(i,bots[i].target(g.view(i))) for i in ids]
            for i,t in choices:
                g.vote(i,t)
    ballots = [dict(b.votes) for b in g.view().events if isinstance(b,Ballot) and b.round==1]
    return samples,ballots,g.roles,g.outcome.side
