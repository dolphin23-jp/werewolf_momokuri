"""Repeated simultaneous voting subgames, starting with the actual opponents.

Each policy sees only the frozen public features and its own policy assignment.
The referee alone sees the cast and the other players' roles. An unfinished
game contributes zero, not a draw or an estimate of eventual victory.
"""
from collections import Counter
from math import fsum

from momokuri.ballot import VILLAGE
from momokuri.learning import candidates
from momokuri.outcome import evaluate, Side
from momokuri.roles import Role

TEAMS = {"village": VILLAGE, "wolves": {Role.WOLF,Role.MADMAN}}


def action(x, i, weights):
    j = max(candidates(x,i), key=lambda item:fsum(
        a*b for a,b in zip(item[1],weights,strict=True)))[0]
    return x["ids"][j]


def substitute(games, team, weights):
    if weights is None:
        return games
    result = []
    for g in games:
        rounds = []
        for turn in g["rounds"]:
            x = turn["x"]
            votes = [action(x,i,weights) if Role(g["roles"][seat]) in TEAMS[team] else turn["votes"][i]
                     for i,seat in enumerate(x["ids"])]
            rounds.append(dict(turn,votes=votes))
        result.append(dict(g,rounds=rounds))
    return result


def score(games, team):
    values=[]
    for g in games:
        roles = tuple(map(Role,g["roles"]))
        reward = 0
        for turn in g["rounds"]:
            first, *rest = Counter(turn["votes"]).most_common(2)
            if rest and first[1] == rest[0][1]:
                continue
            result = evaluate(roles, frozenset(turn["x"]["ids"])-{first[0]})
            if result:
                reward += 1 if result.side == Side(team) else -1
        values.append(reward/len(g["rounds"]))
    return fsum(values)/len(values)


def compete(train,valid,test,dataset,fit,iterations=3):
    """Fit responses to the previous round, validate against the entire archive.
    Select before opening test results. Never apply these proxy policies in play.
    """
    archive = {name:[None] for name in TEAMS}
    champions = {name:None for name in TEAMS}
    trace = []
    for n in range(iterations):
        updates = {}
        for team,other in (("village","wolves"),("wolves","village")):
            opponents = archive[other]
            # One-step deviations against the previous team and each archived
            # opponent. Any changes are simultaneous within the next round.
            own = substitute(train,team,champions[team])
            profiles = [g for rival in opponents for g in substitute(own,other,rival)]
            w = fit(dataset(profiles,"policy",TEAMS[team]),.01).tolist()
            options = [*archive[team],w]
            opponents_dev = [g for rival in opponents for g in substitute(valid,other,rival)]
            utility = [score(substitute(opponents_dev,team,policy), team) for policy in options]
            best = max(range(len(options)),key=utility.__getitem__)
            updates[team] = (w,best)
            trace.append(dict(generation=n+1,team=team,validation=utility,chosen=best,weights=w))
        for team,(w,champion) in updates.items():
            archive[team].append(w)
            champions[team] = archive[team][champion]
        # An unsuccessful challenger remains an opponent, not a teammate.
    matrix = []
    for village in (None, champions["village"]):
        for wolves in (None, champions["wolves"]):
            matchup = substitute(substitute(test,"village",village),"wolves",wolves)
            matrix.append({team:score(matchup,team) for team in TEAMS})
    return dict(trace=trace, test_matrix=matrix, replaces={t:w is not None for t,w in champions.items()})
