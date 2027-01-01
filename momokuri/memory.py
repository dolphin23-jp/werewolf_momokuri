"""Reconstruct private estimates at earlier ballots without leaking later knowledge."""

from dataclasses import dataclass, replace
from functools import lru_cache

from .events import Ballot, Phase, Speech, View
from .inference import infer
from .positions import positions
from .version import coordinated, audited


@dataclass(frozen=True)
class Outlook:
    day: int
    suspicion: tuple[tuple[int, float], ...]
    credibility: tuple[tuple[int, float], ...]


@dataclass(frozen=True)
class Memory:
    """Distinguish public commitments from what this seat actually believed."""

    proposals: tuple[tuple[int, int], ...]
    endorsements: tuple[tuple[int, int], ...]
    votes: tuple[tuple[int, int, int], ...]
    outlooks: tuple[Outlook, ...]


@lru_cache(maxsize=128)
def _outlook(snapshot: View, revision: tuple[bool, bool]) -> Outlook:
    # Cache only summaries, never a pool of large weighted roster masks.
    belief = infer(snapshot)
    others = sorted(snapshot.alive - {snapshot.seat})
    return Outlook(snapshot.day, tuple((i, belief.hostility(i)) for i in others),
                   tuple(sorted(belief.credibility().items())))


def statements(view: View) -> tuple[Speech, ...]:
    if coordinated.get():
        own = [e for e in view.events if isinstance(e, Speech) and e.actor == view.seat]
        active = {day: positions(view.events, day).get(view.seat) for day in {e.day for e in own}}
        return tuple(e if active[e.day] == e else replace(e, nomination=None)
                     for e in own if e.trust is not None or active[e.day] == e)
    return tuple(e for e in view.events if isinstance(e, Speech) and e.actor == view.seat
                 and (e.nomination is not None or e.trust is not None))


def recall(view: View) -> Memory:
    """Recover each opening-ballot outlook, even across death and revival.

    Ended views have already revealed the full roster. Use pre-reveal
    snapshots from the game or its replay instead.
    """
    if not isinstance(view, View) or view.seat is None or view.phase is Phase.ENDED:
        raise ValueError("a seat-specific view before the final reveal is required")
    spoken = statements(view)
    votes, outlooks = [], []
    for n, event in enumerate(view.events):
        if not isinstance(event, Ballot):
            continue
        cast = dict(event.votes)
        if view.seat not in cast:
            continue
        votes.append((event.day, event.round, cast[view.seat]))
        if event.round == 1:
            snapshot = replace(
                view, day=event.day, phase=Phase.VOTING, alive=frozenset(cast),
                events=view.events[:n], private=tuple(a for a in view.private if a.night < event.day),
                minutes=0, round=1, own_vote=None, requested_silence=False,
            )
            outlooks.append(_outlook(snapshot, (audited.get(), coordinated.get())))
    return Memory(tuple((e.day, e.nomination) for e in spoken if e.nomination is not None),
                  tuple((e.day, e.trust) for e in spoken if e.trust is not None),
                  tuple(votes), tuple(outlooks))


def preface(view: View, target: int, trust: int | None = None) -> str:
    """Quote only explicit public positions. A proposed vote need not have been cast."""
    past = statements(view)
    previous = next((e for e in reversed(past) if e.nomination is not None), None)
    for e in reversed(past):
        if e.nomination == target:
            break
        if e.trust == target:
            return f"{e.day}日目は席{target}の話を信じたけど、見直したよ。"
    if trust is not None:
        for e in reversed(past):
            if e.trust == trust:
                break
            if e.nomination == trust:
                return f"{e.day}日目は席{trust}を疑ったけど、今は見方が変わったよ。"
    if previous and previous.nomination in view.alive:
        if previous.nomination != target:
            return f"{previous.day}日目は席{previous.nomination}を推したけど、考え直したよ。"
        return f"候補は{previous.day}日目と同じだよ。"
    return ""
