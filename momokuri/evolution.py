"""Offline coevolution. Play the real F controller with a shortened discussion.

All candidates in one generation face the same deals. Only the evaluator sees
outcomes. No learned state is written while a human is playing.
"""
from collections import Counter
from dataclasses import asdict, astuple
from itertools import product
from random import Random

from ._council import council
from ._counterplay import counter_cover, raid
from ._policy import BASE, Policy, policy
from .claims import records
from .discovery import TOWN
from .events import Claim, Phase
from .game import Game
from .outcome import Side
from .roles import Role as R
from .talk import propose_claim


def _role(v):
    return dict(v.known_roles)[v.seat]


def _claim(v, seed):
    own = _role(v)
    if own in TOWN:
        return propose_claim(v, seed=seed)
    if v.day != 2 or own is R.FOX:
        return None
    rng = Random(f"cover:{seed}:{v.seat}")
    card = counter_cover(v, seed) if own is R.WOLF else rng.choice(TOWN)
    if card is R.SEER:
        t = rng.choice(sorted(v.alive - {v.seat, 0}))
        return Claim(card, 1, t, rng.random() < .25)
    return Claim(card)


def _ballot(v, plan, seed):
    own = _role(v)
    others = v.alive - {v.seat}
    if own in TOWN and plan.target in others:
        return plan.target
    if own in (R.WOLF, R.SPY, R.MADMAN):
        pack = {i for i, r in v.known_roles if r is R.WOLF}
        targets = others - pack
        if targets:
            # A common public counter-proposal. Madmen do not see the pack.
            return min(targets, key=lambda t: (t not in plan.cleared, t != 0, t))
    return Random(f"vote:{seed}:{v.day}:{v.round}:{v.seat}").choice(sorted(others))


def _scan(v, plan, seed):
    if plan and plan.scan and plan.scan[0] == v.seat:
        return plan.scan[1]
    if plan and v.seat in plan.testers:
        return 0
    fresh = v.alive - {v.seat, 0}
    tested = {c.target for c in records(v.events).get(v.seat, ())}
    safe = set(plan.cleared) if plan else set()
    choices = (fresh - tested - safe) or (fresh - tested) or fresh
    return Random(f"scan:{seed}:{v.day}").choice(sorted(choices))


def match(seed, candidate):
    """A scenario seed determines a deal, never an input to search scoring."""
    token = policy.set(candidate)
    try:
        game = Game("F", seed=seed)
        if game.roles[0] is not R.FOX or not candidate.pack:
            raise ValueError("expected a first-seat fox scenario and a pack policy")
        for _ in range(60):
            if game.outcome:
                return game.outcome.side
            plan = council(game.view())
            if game.phase is Phase.DAY:
                for i in sorted(game.alive):
                    claim = _claim(game.view(i), seed)
                    if claim:
                        game.claim(i, claim)
                game.open_voting()
            elif game.phase is Phase.VOTING:
                if not plan:
                    raise RuntimeError("incomplete training ledger")
                for i in sorted(game.alive):
                    game.vote(i, _ballot(game.view(i), plan, seed))
            else:
                attack, scans, guards, depart = 0, {}, {}, False
                for i in sorted(game.alive):
                    v = game.view(i)
                    own = _role(v)
                    if own is R.SEER:
                        scans[i] = _scan(v, plan, seed)
                    elif game.day > 1:
                        if own is R.HUNTER:
                            guards[i] = dict(plan.guards)[i]
                        elif own is R.WOLF:
                            attack = raid(v)[0]
                        elif own is R.SPY:
                            wolves = sum(r is R.WOLF and j in v.alive for j, r in v.known_roles)
                            depart = len(v.alive) <= wolves*2 + 2
                game.resolve_night(attack=attack, divinations=scans, guards=guards, depart=depart)
        raise RuntimeError("training game failed to end")
    finally:
        policy.reset(token)


def scenarios(start, count):
    seeds = []
    while len(seeds) < count:
        if Game("F", seed=start).roles[0] is R.FOX:
            seeds.append(start)
        start += 1
    return seeds


def _mutations(parent, rng, size):
    population = [parent]
    while len(population) < size:
        genes = list(astuple(parent))
        for i in rng.sample(range(len(genes)), 2):
            genes[i] = rng.randint(1, 10)
        child = type(parent)(*genes)
        if child not in population:
            population.append(child)
    return population


def _fixture(task):
    seed, candidate = task
    return match(seed, candidate)


def tournament(villages, packs, seeds, mapper=map):
    """Select for the worst opponent first, then pooled performance. Ties keep incumbents."""
    grid = list(product(villages, packs))
    tasks = [(seed, Policy(v, p)) for seed in seeds for v, p in grid]
    results = list(mapper(_fixture, tasks))
    cells = [Counter(results[i::len(grid)]) for i in range(len(grid))]

    def score(c, side):
        return 2*c[side] + c[Side.DRAW]

    def fitness(axis, idx, side):
        points = [score(c, side) for c, pair in zip(cells, grid) if pair[axis] == idx]
        return min(points), sum(points)

    v = max(villages, key=lambda x: fitness(0, x, Side.VILLAGE))
    p = max(packs, key=lambda x: fitness(1, x, Side.WOLVES))
    winner = Policy(v, p)
    return winner, dict(seeds=seeds, games=len(results), selected=asdict(winner),
                        villages=list(map(asdict, villages)), packs=list(map(asdict, packs)),
                        matrix=[cells[i:i+len(packs)] for i in range(0, len(cells), len(packs))])


def train(*, seed=33001, generations=3, size=3, deals=24, mapper=map):
    if not (1 <= size <= 12 and generations >= 1 and deals >= 1):
        raise ValueError("use 1..12 candidates and positive generations and deals")
    rng, current, history = Random(seed), BASE, []
    start = seed
    for _ in range(generations):
        seeds = scenarios(start, deals)
        current, report = tournament(_mutations(current.village, rng, size),
                                     _mutations(current.pack, rng, size), seeds, mapper)
        history.append(report)
        start = seeds[-1] + 1
    # Evaluate on new boards with both original and evolved opponents.
    _, validation = tournament([BASE.village, current.village], [BASE.pack, current.pack],
                               scenarios(start, deals*2), mapper)
    return dict(seed=seed, initial=asdict(BASE), champion=asdict(current),
                history=history, validation=validation)
