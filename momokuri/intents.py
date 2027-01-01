"""Read motives from public actions, without access to the speaker's plan."""

from dataclasses import dataclass
from enum import StrEnum, auto
from functools import lru_cache
from typing import TYPE_CHECKING

from .claims import records
from .version import coordinated
from .events import DialogueKind as K, Ballot, Dawn, Phase, Speech, View
from .rebuttal import unbroken
from .roles import Role

if TYPE_CHECKING:
    from .inference import Belief


class IntentKind(StrEnum):
    DEFEND = auto()
    BUS = auto()
    STEER = auto()


@dataclass(frozen=True)
class _Link:
    """At this point the actor proposed removing a critic of the focus."""

    day: int
    critic: int
    focus: int
    black: bool


@dataclass(frozen=True)
class IntentRead:
    """One listener's hypothesis. The public citation identifies only a proposal."""

    day: int
    number: int
    actor: int
    target: int
    kind: IntentKind
    focus: int
    points: float
    link: _Link
    earlier: _Link | None = None

    @property
    def citation(self) -> tuple[int, int]:
        return self.day, self.number


@dataclass(frozen=True)
class _Cue:
    day: int
    number: int
    actor: int
    target: int
    link: _Link | None  # Who would benefit if this critic were removed?
    opposition: frozenset[int]  # Distinct voices against target before the proposal.
    pressure: frozenset[int]  # Was the speaker already under scrutiny?
    witness: int | None  # Source of the report endorsed by the critic.
    disputed: bool


def _cue(variant, speech, number, ledger, proposals, votes, alive):
    today = {i: e.nomination for i, e in proposals.items() if not e.cites}
    actor, target = speech.actor, speech.nomination
    if speech.trust is not None or speech.reason or speech.cites:
        return None  # A question about a proposal must not recursively create new evidence.

    blacks = {i: {c.target for c in history if c.role is Role.SEER and c.is_wolf}
              for i, history in ledger.items()}
    own, rival = ledger.get(actor, ()), ledger.get(target, ())
    if (target in blacks.get(actor, ()) or actor in blacks.get(target, ())
            or (target in proposals and proposals[target].nomination == actor)):
        return None  # Own result or direct self-defense.
    if own and rival and own[0].role is rival[0].role:
        if own[0].role is Role.SEER and variant != "A":
            return None  # In A there can be two genuine seers.
        if any(a.target == b.target and a.is_wolf != b.is_wolf
               for a in own if a.is_wolf is not None for b in rival):
            return None

    def voices(seat):
        return frozenset(i for i in alive - {actor, target}
                         if today.get(i, votes.get(i)) == seat or seat in blacks.get(i, ()))

    # Ambiguous attacks do not identify a single beneficiary.
    accused = (blacks.get(target, set()) | {today.get(target)}) & alive
    link = None
    disputed = False
    if len(accused) == 1:
        focus, = accused
        if any(c.target == focus and c.is_wolf is False for c in own):
            return None  # Defending one's own white is expected.
        if focus != actor:
            link = _Link(speech.day, target, focus, focus in blacks.get(target, ()))
            disputed = today.get(focus) == target or target in blacks.get(focus, ())
    witness = proposals[target].trust if link and not link.black else None
    if witness is not None and link.focus not in blacks.get(witness, ()):
        witness = None
    return _Cue(speech.day, number, actor, target, link, voices(target), voices(actor), witness, disputed)


@lru_cache(maxsize=128)
def _cues(variant, events, coordinated_play):
    """Freeze the public context at each proposal, independently of who is listening."""
    alive, votes, today = set(range(10)), {}, {}
    number = 0
    proposals = {}
    for n, event in enumerate(events):
        if isinstance(event, Dawn):
            number = 0
            today = {}
            alive.difference_update(event.missing)
            if event.revived is not None:
                alive.add(event.revived)
        elif isinstance(event, Ballot):
            votes = dict(event.votes)
            if event.executed is not None:
                alive.discard(event.executed)
        elif isinstance(event, Speech):
            number += 1
            if coordinated_play and event.dialogue:
                if event.dialogue.kind is K.WITHDRAW:
                    today.pop(event.actor, None)
                    proposals.pop((event.day, event.actor), None)
                if event.dialogue.kind is K.VOTE:
                    continue
            if event.nomination is None:
                continue
            key = event.day, event.actor
            if event.actor in today and today[event.actor].nomination == event.nomination:
                continue  # A repeat cannot move the speaker behind a later crowd.
            today[event.actor] = event
            proposals[key] = (n, _cue(variant, event, number, records(events[:n]), today, votes, alive))
    # A changed proposal replaces the old one. A withdrawn black is no
    # longer grounds for linking two seats, even if the CO is later renewed.
    result = []
    for n, cue in sorted(proposals.values()):
        if not cue:
            continue
        source = cue.target if cue.link and cue.link.black else cue.witness
        if source is None or unbroken(events[n + 1:], source, Role.SEER):
            result.append(cue)
    return tuple(result)


def read_intents(view: View, prior: "Belief"):
    """At most one active reading per actor. Every listener uses the same unadjusted baseline."""
    if view.phase is Phase.ENDED or not any(isinstance(e, Speech) and e.nomination is not None
                                            for e in view.events):
        return [], ()
    cues = _cues(view.variant, view.events, coordinated.get())
    if not cues:
        return [], ()
    idx = prior._index
    trust = prior.credibility()
    voted = {(b.day, i, t) for b in view.events if isinstance(b, Ballot) for i, t in b.votes}

    def opposed(actor, link, until):
        return any(link.day <= day < until and i == actor and target == link.focus
                   for day, i, target in voted)

    links, latest = {}, {}
    for cue in cues:
        actor, target = cue.actor, cue.target
        if view.seat is not None and view.seat in (actor, target, cue.witness):
            continue
        if not prior.hostility(actor):
            continue
        tag = cue.day, cue.number, actor, target
        past = links.get((actor, target))
        # Pressure must pre-date the turn. A lone report and that same
        # reporter's nomination are still just one voice.
        if past and actor in latest and latest[actor].focus == target:
            latest.pop(actor)  # Even a normal change of mind ends the earlier cover.
        if (past and not opposed(actor, past, cue.day) and len(cue.opposition - {view.seat}) >= 2
                and prior.allows({actor: Role.WOLF, target: Role.WOLF})):
            latest[actor] = IntentRead(*tag, IntentKind.BUS, target, 1.0, past)
            continue

        link = cue.link
        if not link or link.focus == view.seat:
            continue
        focus = link.focus
        earlier = links.get((actor, focus))
        links[actor, focus] = link
        if earlier and (earlier.critic == target or opposed(actor, earlier, cue.day)):
            earlier = None
        if opposed(actor, link, view.day + 1):
            continue  # An actual vote against the beneficiary weakens the cover story.
        if trust.get(actor, 0) >= 0.65 or prior.hostility(target) >= 0.65:
            continue
        # An isolated sequence A -> B -> C is too weak. Look for a repeated
        # reversal, a real dispute, a credible black or a likely wolf at C.
        wolf = prior.probability({focus: Role.WOLF})
        credible = link.black and trust.get(target, 0) >= 0.35
        if not (earlier or credible or cue.disputed or cue.witness is not None or wolf >= 0.40):
            continue
        pair = prior.allows({actor: Role.WOLF, focus: Role.WOLF})
        distracted = (cue.witness is not None or bool(cue.pressure - {view.seat})
                      or bool(cue.opposition - {view.seat, focus}))
        defend = pair and (earlier or not distracted)
        kind = IntentKind.DEFEND if defend else IntentKind.STEER
        latest[actor] = IntentRead(*tag, kind, focus, 1.0 if earlier else 0.5, link, earlier)

    factors, pairs = [], {}
    for read in latest.values():
        wolf = idx.mask(read.actor, Role.WOLF)
        if read.kind is not IntentKind.BUS:
            # Diversions may come from a helper or fox who is not a wolf partner.
            hostile = (wolf | idx.mask(read.actor, Role.MADMAN)
                       | idx.mask(read.actor, Role.SPY) | idx.mask(read.actor, Role.FOX))
            factors.append((hostile, read.points))
        if read.kind is not IntentKind.STEER:
            pair = tuple(sorted((read.actor, read.focus)))
            pairs[pair] = max(pairs.get(pair, 0), read.points)
    for (a, b), points in pairs.items():
        factors.append((idx.mask(a, Role.WOLF) & idx.mask(b, Role.WOLF), points))
    return factors, tuple(latest.values())


def describe_intent(read: IntentRead) -> str:
    """Quote the observable sequence, never the strength or a hidden motive as fact."""
    actor, focus, link = read.actor, read.focus, read.link
    action = f"席{focus}に●を出した" if link.black else f"席{focus}を吊ろうと言った"
    if read.kind is IntentKind.BUS:
        return (f"{link.day}日目、席{actor}は{action}席{link.critic}を疑ってたよね。"
                f"{read.day}日目は席{focus}に疑いが集まってから、吊りたいと言い出した。"
                f"身内切りもありそう。私は席{actor}を疑ってる。")
    if read.earlier:
        fact = (f"{read.earlier.day}日目も{read.day}日目も、席{actor}は"
                f"席{focus}を疑った人を吊ろうとしてる。")
    else:
        fact = f"{read.day}日目、席{actor}は{action}席{link.critic}を推したよね。"
    if read.kind is IntentKind.DEFEND:
        return fact + f"席{focus}をかばったのかな。席{actor}が気になる。"
    return fact + f"席{focus}から疑いをそらしたかったのかな。席{actor}の誘導が気になる。"
