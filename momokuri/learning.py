"""Public pre-ballot features shared by the simulator and offline fitting.

No voter identity, card, journal seed, order, future ballot or hidden plan.
Rows are indexed by the sorted living seats, including a masked diagonal.
"""
from math import log

from ._exchange import stances
from .claims import records
from .deliberation import latest
from .events import Ballot, Phase
from .positions import ledger
from .roles import Role

SCHEMA = 1
PUBLIC = ("wolf", "fox", "claim", "trust", "black", "white", "calls",
          "pledges", "proposals", "protected", "previous_votes", "pressure")
PAIR = ("log_prior", "prior", "suspicion", "confidence", "mention", "pledge",
        "last_vote", "own_black", "own_white", "stance", "proposal", "save",
        "reciprocal", "outside_pressure")


def features(view, baseline, belief):
    if (view.phase != Phase.VOTING or view.round != 1 or view.seat is not None
            or view.known_roles or view.private or view.own_vote is not None
            or view.vote_memory or view.outcome is not None
            or any(isinstance(e, Ballot) and e.day >= view.day for e in view.events)):

        raise ValueError("expected a public prefix before the first reveal")
    ids = sorted(view.alive)
    book = ledger(view.events, view.day)
    calls = {i:e.nomination for i,e in book.positions().items()}
    promises = dict(book.votes)
    cases = {i:e.argument for i,(_,e) in latest(view.events, view.day).items()}
    opinions = stances(view.events, view.day)
    stories = records(view.events)
    reports = {(i,c.target):c.is_wolf for i,cs in stories.items() for c in cs
               if c.role == Role.SEER and c.target is not None}
    previous = next((dict(e.votes) for e in reversed(view.events)
                     if isinstance(e, Ballot) and e.day < view.day), {})
    public, pairs = [], []
    for j in ids:
        public.append([belief.probability({j:Role.WOLF}), belief.probability({j:Role.FOX}),
                       int(j in stories), baseline.trust[j] or 0.,
                       sum(t == j and black is True for (_,t),black in reports.items()),
                       sum(t == j and black is False for (_,t),black in reports.items()),
                       sum(t == j for t in calls.values()), sum(calls[i] == j for i in promises),
                       sum(a.target == j for a in cases.values()),
                       sum(a.alternative == j for a in cases.values()),
                       sum(t == j for t in previous.values()), baseline.pressure[j]])
    for i in ids:
        row = baseline.observer(i)
        pairs.append([[log(max(1e-12,row.votes[j])), row.votes[j], row.suspicion[j],
                       row.trust[j] or 0., int(calls.get(i) == j), int(i in promises and calls[i] == j),
                       int(previous.get(i) == j), int(reports.get((i,j)) is True),
                       int(reports.get((i,j)) is False), opinions.get((i,j), 0),
                       int(i in cases and cases[i].target == j), int(i in cases and cases[i].alternative == j),
                       int(calls.get(j) == i), baseline.pressure[j]-row.votes[j]] for j in ids])
    return dict(day=view.day, ids=ids, public=public, pairs=pairs)


def candidates(snapshot, voter):
    """Uniform schema for two different tasks; no self-votes."""
    for target, (pair, public) in enumerate(zip(snapshot["pairs"][voter], snapshot["public"])):
        if target != voter:
            yield target, (*pair, *public)


def vote_distribution(snapshot, voter, weights):
    """Residual multinomial logistic regression over the baseline probabilities."""
    from math import exp, fsum
    scores = [(j, row[0]+fsum(v*w for v,w in zip(row,weights,strict=True)))
              for j,row in candidates(snapshot, voter)]
    peak = max(val for _,val in scores)
    values = [0.] * len(snapshot["ids"])
    for j,val in scores:
        values[j] = exp(val-peak)
    total = fsum(values)
    return [v/total for v in values]


def calibrate(view, baseline, belief):
    """Replace only AI first-vote forecasts. Preserve human and role beliefs."""
    from dataclasses import replace
    from ._model76 import VOTE_WEIGHTS
    x = features(view, baseline, belief)
    observers = []
    for i,seat in enumerate(x["ids"]):
        row = baseline.observer(seat)
        if seat != view.participant:
            votes = [0.] * len(row.votes)
            for j,p in zip(x["ids"],vote_distribution(x,i,VOTE_WEIGHTS)):
                votes[j] = p
            row = replace(row,votes=tuple(votes))
        observers.append(row)
    pressure = tuple(sum(row.votes[t] for row in observers) for t in range(10))
    return replace(baseline, observers=tuple(observers),pressure=pressure)


def snapshot(view):
    from .perspective import perspective
    before, after = perspective(view, learned=False), perspective(view, learned=True)
    return [(view.day,i,before.observer(i).votes,after.observer(i).votes)
            for i in sorted(view.alive) if i != view.participant]


def review(events, saved):
    from ._model76 import MODEL_ID, VOTE_ENABLED
    ballots = {b.day:dict(b.votes) for b in events if isinstance(b,Ballot) and b.round == 1}
    rows = []
    for day,actor,prior,model in saved:
        actual = ballots[day][actor]
        def score(prob):
            return dict(top=[i for i,p in enumerate(prob) if p == max(prob)],
                        assigned=prob[actual], brier=sum((p-(i==actual))**2 for i,p in enumerate(prob)))
        rows.append(dict(day=day,actor=actor,actual=actual,before=score(prior),after=score(model)))
    return dict(model=MODEL_ID, active=VOTE_ENABLED, rows=rows)
