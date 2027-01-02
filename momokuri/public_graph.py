"""Phase 81. Permutation-equivariant public input for two prediction tasks.

Only the first victim is distinguished. A pair (i,j) means that i acted
toward j. Neither free text, player IDs, sealed orders nor labels are inputs.
"""
from itertools import combinations

from .events import Ballot, Dawn, Phase, Speech
from .positions import pledge
from .roles import Role

SCHEMA = 1
NODES = ("alive", "first", "day", "A", "B", "C", "F", "missing", "executed",
         "revived", "spoke_today", "spoke_before", "retracted", "replied",
         "missing_today", "executed_yesterday", *(r.value for r in Role))
EDGES = ("black", "white", "saved", "promised", "mention", "endorsed", "proposal",
         "alternative", "previous_vote", "older_vote", "previous_call", "prior_pledge",
         "accused", "black_today", "white_today", "ask")
PAIRS = tuple(combinations(range(1,10),2))


def encode(view):
    if (view.phase != Phase.VOTING or view.round != 1 or view.seat is not None
            or view.outcome or view.known_roles or view.own_vote is not None
            or view.private or view.vote_memory):
        raise ValueError("only public pre-ballot observations")
    nodes = [[0]*len(NODES) for _ in range(10)]
    edges = [[[0]*len(EDGES) for _ in range(10)] for _ in range(10)]
    for i,row in enumerate(nodes):
        row[0:3] = [int(i in view.alive),int(i==0),min(8,view.day)]
        row[3+"ABCF".index(view.variant)] = 1
    for e in view.events:
        if getattr(e,"day",0)>view.day or getattr(e,"night",0)>=view.day:
            raise ValueError("future evidence")
        if isinstance(e,Dawn):
            for i in e.missing:
                nodes[i][7] = 1
                nodes[i][14] = int(e.day==view.day)
            if e.revived is not None:
                nodes[e.revived][9] = 1
        elif isinstance(e,Ballot):
            if e.day>=view.day:
                raise ValueError("ballot already revealed")
            if e.executed is not None:
                nodes[e.executed][8] = 1
                nodes[e.executed][15] = int(e.day==view.day-1)
            for i,t in e.votes:
                edges[i][t][8 if e.day==view.day-1 else 9] += 1
        elif isinstance(e,Speech):
            i = e.actor
            today = e.day==view.day
            nodes[i][10 if today else 11] += 1
            if e.rebuttal:
                nodes[i][13] += 1
            c = e.claim
            if c:
                if c.retract:
                    nodes[i][12] += 1
                nodes[i][NODES.index(c.role.value)] = int(not c.retract)
                if c.target is not None:
                    edge = edges[i][c.target]
                    if c.is_wolf is None:
                        edge[2] += 1
                    else:
                        edge[0 if c.is_wolf else 1] += 1
                        if today:
                            edge[13 if c.is_wolf else 14] += 1
            if e.nomination is not None:
                edge = edges[i][e.nomination]
                edge[4 if today else 10] += 1
                if pledge(e):
                    edge[3 if today else 11] += 1
                if e.reason:
                    edge[12] += 1
            if e.trust is not None:
                edges[i][e.trust][5] += 1
            if e.argument and today:
                edges[i][e.argument.target][6] += 1
                edges[i][e.argument.alternative][7] += 1
            if e.dialogue and e.dialogue.to is not None and today:
                edges[i][e.dialogue.to][15] += 1
    return nodes,edges
