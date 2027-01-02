"""One real intervention per clone. Keep moderator labels out of observation."""

from copy import deepcopy
from random import Random

from momokuri.events import Phase, Ballot, Speech
from momokuri.roles import Role
from momokuri.session import _event
from examples.lab86.arena import players, finish, fork

N = 48


def play(root, target, kind, text="", index=None, runs=N):
    r = deepcopy(root)
    s, g = r.session, r.session.game
    if (
        g.phase != Phase.DAY
        or s.human != 1
        or target not in g.alive - {1}
        or g.view(1).own_vote is not None
        or 1 not in g.alive
    ):
        raise ValueError("この局面で選べない投票先です。")
    n = len(g.view().events)
    start = g.minutes
    if kind == "declare":
        r.act(dict(type="speak", text=f"席{target}に投票する"))
    elif kind == "neutral":
        r.act(dict(type="speak", text="少し考えたい。"))
        line = g.view().events[-1]
        if line.dialogue or line.nomination is not None:
            raise ValueError("non-neutral control")
    elif kind == "custom":
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 320:
            raise ValueError("発言は1〜320文字です。")
        r.act(dict(type="speak", text=text))
    elif kind == "argue":
        r.act(dict(type="argue", index=index))
    elif kind != "quiet":
        raise ValueError("未対応の介入です。")
    cost = start - g.minutes
    for _ in range(60):
        if g.phase != Phase.DAY or s._done:
            break
        r.act(dict(type="step"))
    if g.phase == Phase.DAY:
        r.act(dict(type="end_day"))
    r.act(dict(type="vote", target=target))
    events = g.view().events[n:]
    first = next(b for b in events if isinstance(b, Ballot))
    # Same realized deal, fresh subsequent bot draws, matched across interventions.
    endings = []
    for z in range(runs):
        stream = f"roll86/{s.seed}/{z}"
        h = fork(g)
        h._night_rng = Random("night/" + stream)
        h._display_rng = Random("display/" + stream)
        bots = players(stream, z % 3)
        for event in h.view().events:
            if isinstance(event, Speech) and event.claim:
                bots[event.actor].cover = None if event.claim.retract else event.claim.role
        # A production wolf may have claimed hunter, noble, etc. Such a
        # claim cannot carry a black/white reading in the compact simulator.
        for bot in bots:
            if bot.cover not in (None, Role.SEER, Role.MEDIUM):
                bot.bluff = False
        endings.append(finish(h, bots, stream, z % 3))
    return r, dict(
        kind=kind,
        target=target,
        index=index,
        cost=cost,
        lines=[_event(e) for e in events if isinstance(e, Speech)],
        votes=dict(first.votes),
        executed=first.executed,
        endings=endings,
    )


def complete(r):
    """Continue with the normal engine. Seat 1 abstains from speech from now on."""
    s, g = r.session, r.session.game
    for _ in range(400):
        if g.outcome:
            return dict(record=r.export(), side=str(g.outcome.side))
        if g.phase == Phase.DAY and s._done:
            r.act(dict(type="end_day"))
        elif g.phase == Phase.VOTING and 1 in g.alive:
            action = r._run(s._choice, s._ai_view(1))
            r.act(dict(type="vote", target=action.target))
        else:
            r.act(dict(type="step"))
    raise RuntimeError("unfinished game")
