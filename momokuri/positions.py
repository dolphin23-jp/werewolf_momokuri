"""One interpretation of public voting language, shared by listeners and actors."""
from dataclasses import dataclass
from functools import lru_cache

from .roles import Role
from .events import DialogueKind as K, Speech
from .version import audited, coordinated


def indirect(event):
    return bool(event.dialogue and event.dialogue.kind in (K.VOTE, K.ANSWER))


def pledge(event: Speech) -> bool:
    """A question, vote request, casual suspicion or ability agreement binds no vote."""
    if event.nomination is None or event.reason or event.cites:
        return False
    if event.dialogue:
        return event.dialogue.kind in (K.AGREE, K.NOMINATE, K.FOLLOW, K.COUNTER, K.FOX, K.PP)
    return any(word in event.text for word in (
        "吊りたい", "投票したい", "入れたい", "票を合わせ", "吊ろう", "投票する", "に入れる"))


def positions(events, day):
    """One latest position per speaker. A replacement does not add a second voice."""
    if coordinated.get() and audited.get():
        return ledger(events, day).positions()
    calls = {}
    for e in events:
        if not isinstance(e, Speech) or e.day != day or e.nomination is None:
            continue
        if audited.get() and indirect(e) and e.actor in calls and pledge(calls[e.actor]):
            continue
        calls[e.actor] = e
    return calls


_POWER = {K.DIVINE: Role.SEER, K.GUARD: Role.HUNTER, K.REVIVE: Role.MAGICIAN}


@dataclass(frozen=True)
class Commitments:
    """Immutable references to public speech. Numbers are one-based within a day."""
    speeches: tuple[Speech, ...]
    votes: tuple[tuple[int, int], ...]
    mentions: tuple[tuple[int, int], ...]
    powers: tuple[tuple[int, K, int], ...]
    requests: tuple[int, ...]
    changes: tuple[tuple[int, int], ...]  # superseded speech -> replacement or withdrawal

    def positions(self):
        return {i: self.speeches[n-1] for i, n in {**dict(self.mentions), **dict(self.votes)}.items()}

    def orders(self, kind, alive):
        result = {}
        for actor, action, number in self.powers:
            target = self.speeches[number-1].dialogue.target
            if actor in alive and kind is action and (target in alive) != (kind is K.REVIVE):
                result[actor] = target
        return result

    def summary(self):
        return dict(votes=[(actor, self.speeches[n-1].nomination, n) for actor, n in self.votes],
                    powers=[(actor, kind, self.speeches[n-1].dialogue.target, n)
                            for actor, kind, n in self.powers], changes=self.changes)


def ledger(events, day):
    return _build(tuple(e for e in events if isinstance(e, Speech) and e.day == day))


@lru_cache(maxsize=64)
def _build(today):
    votes, mentions, powers = {}, {}, {}
    requests, changes = [], []
    for n, e in enumerate(today, 1):
        i, msg = e.actor, e.dialogue
        if e.claim:
            for key in tuple(powers):
                if key[0] == i and (e.claim.retract or e.claim.role is not _POWER[key[1]]):
                    changes.append((powers.pop(key), n))
        if msg and msg.kind is K.WITHDRAW:
            if i in votes:
                changes.append((votes.pop(i), n))
            mentions.pop(i, None)
            continue
        if msg and (msg.kind in _POWER or msg.kind is K.VOTE):
            requests.append(n)
        if msg and msg.kind is K.AGREE and msg.reply_to and 0 < msg.reply_to < n:
            source = today[msg.reply_to-1]
            request = source.dialogue
            if (request and request.kind in _POWER and request.to == i
                    and source.actor == msg.to and request.target == msg.target):
                key = i, request.kind
                if key in powers:
                    changes.append((powers[key], n))
                powers[key] = n
        if pledge(e):
            if i in votes:
                changes.append((votes[i], n))
            votes[i] = n
        elif e.nomination is not None and not (msg and msg.kind is K.VOTE):
            mentions[i] = n
    return Commitments(today, tuple(votes.items()), tuple(mentions.items()),
                       tuple((i, k, n) for (i, k), n in powers.items()), tuple(requests), tuple(changes))


def proposals(events, day):
    """Effective proposals for consumers that used raw nominations before 43."""
    if coordinated.get():
        return positions(events, day)
    return {e.actor: e for e in events if isinstance(e, Speech)
            and e.day == day and e.nomination is not None}


def targets_by_actor(events, day):
    return {i: e.nomination for i, e in proposals(events, day).items()}
