"""Evidence about a pair of wolves, reconstructed from public exchanges and open ballots."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from enum import StrEnum, auto
from functools import lru_cache
from typing import TYPE_CHECKING

from .claims import black_reports
from .version import coordinated
from .events import DialogueKind as K, Ballot, Phase, Speech, View
from .intents import IntentKind, IntentRead, _cues
from .roles import Role

if TYPE_CHECKING:
    from .inference import Belief


class LineKind(StrEnum):
    COVER = auto()
    ALIGN = auto()
    PARTNER = auto()
    FEUD = auto()
    DISTANCE = auto()
    RIVAL = auto()


@dataclass(frozen=True)
class LineRead:
    """One bounded adjustment, with an earlier public proposal as its anchor."""

    kind: LineKind
    actor: int
    other: int
    citation: tuple[int, int]
    points: float
    reason: str
    sources: frozenset[int] = frozenset()

    @property
    def pair(self) -> tuple[int, int]:
        return _pair(self.actor, self.other)


def _pair(a, b):
    return (min(a, b), max(a, b))


@lru_cache(maxsize=128)
def _patterns(variant, events, coordinated_play) -> tuple[LineRead, ...]:
    """No seat knowledge here. Count days, not the number of runoff rounds."""
    first, executed, voted = {}, {}, defaultdict(set)
    for e in events:
        if not isinstance(e, Ballot):
            continue
        if e.round == 1:
            first[e.day] = dict(e.votes)
        if e.executed is not None:
            executed[e.day] = e.executed
        for a, b in e.votes:
            voted[_pair(a, b)].add(e.day)
    if not first:
        return ()

    # Cues freeze who was attacking whom when each proposal was made.
    cues = _cues(variant, events, coordinated_play)
    proposals = {}
    ordinals = Counter()
    for n, e in enumerate(events):
        if not isinstance(e, Speech):
            continue
        ordinals[e.day] += 1
        if coordinated_play and e.dialogue:
            if e.dialogue.kind is K.WITHDRAW:
                proposals.pop((e.day, e.actor), None)
            if e.dialogue.kind is K.VOTE:
                continue
        if e.nomination is not None:
            key = e.day, e.actor
            if key not in proposals or proposals[key][0].nomination != e.nomination:
                proposals[key] = e, ordinals[e.day], n

    result = []
    covers = defaultdict(list)
    for cue in cues:
        link = cue.link
        if not link or link.focus == 0 or cue.actor == 0:
            continue
        a, b, day = cue.actor, link.focus, cue.day
        pair = _pair(a, b)
        if voted[pair]:
            continue
        sources = frozenset(i for i in (link.critic, cue.witness) if i is not None)
        action = f"席{b}に●を出した" if link.black else f"席{b}を吊ろうとした"
        fact = f"{day}日目、席{a}は{action}席{link.critic}を推した。"
        anchor = day, cue.number
        if executed.get(day) == b:
            # The execution is observable. Its victim's card is still a hypothesis.
            result.append(LineRead(LineKind.PARTNER, a, b, anchor, 1.5,
                                   fact + f"あの日に吊られた席{b}が狼なら、仲間を守りたかったのかも。", sources))
        for old in covers[pair]:
            if old.day == day or old.target == link.critic:
                continue
            prior = frozenset(i for i in (old.target, old.witness) if i is not None)
            earlier = f"{old.day}日目は席{old.actor}が席{old.link.focus}を疑った席{old.target}を推した。"
            motive = "同じ人を二度もかばってるのかな。" if a == old.actor else "かばい合いを疑ってる。"
            result.append(LineRead(LineKind.COVER, a, b, anchor, 1.5,
                                   earlier + fact + motive, sources | prior))
        covers[pair].append(cue)
        for when, votes in first.items():
            if when == day or a not in votes or votes[a] != votes.get(b):
                continue
            recipient = votes[a]
            if sum(i == recipient for i in votes.values()) * 2 >= len(votes):
                continue  # Joining a majority has little to say about a pair.
            common = f"{when}日目の初票は二人とも席{recipient}。席{a}と席{b}のつながりが気になる。"
            result.append(LineRead(LineKind.ALIGN, a, b, anchor, 1.0, fact + common, sources))

    # Ordinary mutual accusations are ambiguous until the ballot opens.
    # Do not read a cited discrepancy, endorsement or direct black as theatre.
    plain = {(c.day, c.actor) for c in cues}
    for (day, a), (e, number, pos) in proposals.items():
        b = e.nomination
        if a == 0 or b == 0 or day not in first or e.reason or e.trust is not None or e.cites:
            continue
        pair = _pair(a, b)
        votes = first[day]
        if a not in votes or b not in votes:
            continue
        anchor = day, number
        if len(voted[pair]) >= 2 and votes.get(a) == b:
            result.append(LineRead(LineKind.RIVAL, a, b, anchor, -0.5,
                                   f"席{a}と席{b}は別の日にも片方がもう一方に投票している。"))
        if voted[pair] or (day, a) not in plain:
            continue
        other = proposals.get((day, b))
        if other and other[0].nomination == a:
            response, index, later = other
            if response.reason or response.cites or response.trust is not None:
                continue
            # A direct reply isn't a plain cue. Check both speakers' active
            # results at the time of the reply, including a CO between turns.
            blacks = black_reports(events[:max(pos, later)])
            if a in blacks.get(b, ()) or b in blacks.get(a, ()):
                continue
            fact = (f"{day}日目、席{a}と席{b}はお互いを吊ろうと言ってたのに、"
                    f"初票は席{a}が席{votes[a]}、席{b}が席{votes[b]}。対立を演じたのかも。")
            result.append(LineRead(LineKind.FEUD, a, b, anchor, 1.5, fact))
            result.append(LineRead(LineKind.FEUD, b, a, (day, index), 1.5, fact))
        elif votes[a] == votes[b] and sum(i == votes[a] for i in votes.values()) * 2 < len(votes):
            fact = (f"{day}日目に席{a}が席{b}を推したのに、初票は二人とも席{votes[a]}。"
                    "わざと距離を取った可能性があるよ。")
            result.append(LineRead(LineKind.DISTANCE, a, b, anchor, 0.5, fact))
    return tuple(result)


def read_lines(view: View, prior: "Belief", intents: tuple[IntentRead, ...]):
    """Use the strongest independent observation per pair, including executed members."""
    if view.phase is Phase.ENDED or not any(isinstance(e, Speech) and e.nomination is not None
                                            for e in view.events):
        return [], ()
    credited = Counter()
    for read in intents:
        if read.kind is not IntentKind.STEER:
            pair = _pair(read.actor, read.focus)
            credited[pair] = max(credited[pair], read.points)

    best = {}
    for read in _patterns(view.variant, view.events, coordinated.get()):
        pair = read.pair
        if view.seat in pair or view.seat in read.sources:
            continue
        if not prior.allows({i: Role.WOLF for i in pair}):
            continue
        if read.points > 0:
            remaining = read.points - credited[pair]
            if remaining <= 0:
                continue
            read = replace(read, points=remaining)
        rank = (abs(read.points), read.actor in view.alive, read.citation)
        if pair not in best or rank > best[pair][0]:
            best[pair] = rank, read
    lines = tuple(read for _, read in best.values())
    masks = Counter()
    for read in lines:
        a, b = read.pair
        masks[read.points] |= prior._index.mask(a, Role.WOLF) & prior._index.mask(b, Role.WOLF)
    return [(mask, points) for points, mask in masks.items()], lines
