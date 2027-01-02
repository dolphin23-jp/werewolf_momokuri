"""Find a viable counter-candidate without seeing a single unsealed vote."""
from collections import Counter
from dataclasses import dataclass

from ._plan import Plan, Tactic
from .version import coordinated, skeptical
from .ballot import declarations, firm
from .claims import records
from .events import Ballot, Dawn, DialogueKind, Phase, Speech, View
from .positions import targets_by_actor
from .roles import Role
from .version import audited


def _living_opening_fox(view):
    # B can also have a surviving first seat, due to the slave substitution.
    if audited.get() and view.variant == "B":
        return False
    return 0 in view.alive and any(
        isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing for e in view.events)


@dataclass(frozen=True)
class Rally:
    threatened: int
    target: int
    supporters: tuple[int, ...]
    pressure: int

    def statement(self, view: View, previous: int | None = None) -> Plan:
        witness = self.supporters[0]
        if previous is not None:
            lead = f"さっきは席{previous}を挙げたけど、票が割れそう。"
        elif self.threatened == view.seat:
            lead = "私に票が集まっているね。もう一人の候補も比べてほしい。"
        else:
            lead = f"席{self.threatened}だけに話が集中してるのが気になる。"
        if len(self.supporters) >= 2:
            reason = f"席{witness}と席{self.supporters[1]}が挙げた席{self.target}に票を合わせたい。"
        else:
            reason = f"席{witness}の案に乗って、私も席{self.target}に入れたい。本人の考えは？"
        return Plan(self.target, lead + reason, tactic=Tactic.RALLY, focus=self.threatened)


def rally(view: View) -> Rally | None:
    """Same public inputs for both partners. Re-evaluate from scratch after a tie."""
    if (view.phase not in (Phase.DAY, Phase.VOTING) or view.round != 1
            or dict(view.known_roles).get(view.seat) is not Role.WOLF):
        return None
    pack = {i for i, r in view.known_roles if r is Role.WOLF and i in view.alive}
    if len(pack) != 2:
        return None
    calls = declarations(view)
    outsiders = {i: e for i, e in calls.items() if i in view.alive - pack and e.nomination in view.alive}
    if skeptical.get():
        # Don't launch a coordinated rescue relying on a vote whose own
        # public justification points elsewhere.
        from .motivation import read
        outsiders = {i: e for i, e in outsiders.items()
                     if not ((r := read(view.events, view.day, i)) and r.reliance < .5)}
    tally = Counter(e.nomination for e in outsiders.values())
    exposed = max(sorted(pack), key=tally.__getitem__)
    if tally[exposed] < 2:
        return None
    if any(i in pack and e.nomination in pack and firm(e) for i, e in calls.items()):
        return None  # Do not undo a publicly committed sacrifice.
    if _living_opening_fox(view):
        return None  # Publicly known fox comes first.
    ledger = records(view.events)
    reports = [c for actor in pack for c in ledger.get(actor, ()) if c.role is Role.SEER]
    whites = {c.target for c in reports if c.is_wolf is False}
    blacks = {c.target for c in reports if c.is_wolf and c.target in view.alive}
    if blacks & pack:
        return None  # Already staked a seer story on the sacrifice.
    options = tally.keys() - pack - whites
    # A participant does not run our policy. Count their support only for
    # the alternative they have actually proposed, never a sealed ballot.
    if view.participant in pack:
        request = calls.get(view.participant)
        if not request or not firm(request):
            return None
        options &= {request.nomination}
    if blacks:
        options &= blacks
    if not options:
        return None
    # Only completed ballots can change the credibility of a public promise.
    prior = targets_by_actor(view.events, view.day - 1)
    cast = next((dict(e.votes) for e in view.events if isinstance(e, Ballot)
                 and e.day == view.day - 1), {})

    def score(t):
        if skeptical.get():
            def support(i, e):
                scenario = read(view.events, view.day, i)
                return (1 + .25 * firm(e)) * (scenario.reliance if scenario else 1.)
            return sum(support(i, e) for i, e in outsiders.items() if e.nomination == t)
        return sum(1 + .25 * firm(e) - .35 * (i in prior and cast.get(i) != prior[i])
                   for i, e in outsiders.items() if e.nomination == t)

    best = max((e.nomination for e in outsiders.values() if e.nomination in options), key=score)
    if tally[best] + 2 < tally[exposed]:
        return None  # No plausible tie even with both votes.
    return Rally(exposed, best, tuple(i for i, e in outsiders.items() if e.nomination == best),
                 tally[exposed])


def accepted_request(view: View, target: int) -> bool:
    """Honor a live partner's request only if both public positions still agree."""
    partner = view.participant
    if (partner is None or partner not in view.alive or view.round != 1
            or dict(view.known_roles).get(partner) is not Role.WOLF
            or target in (partner, view.seat)):
        return False
    if target != 0 and _living_opening_fox(view):
        return False
    calls = declarations(view)
    request, answer = calls.get(partner), calls.get(view.seat)
    today = [e for e in view.events if isinstance(e, Speech) and e.day == view.day]
    if coordinated.get():
        # A request is not the partner's own pledge. Match the actual addressed message.
        request = next((e for e in reversed(today) if e.actor == partner and e.dialogue
                        and e.dialogue.kind is DialogueKind.VOTE and e.dialogue.to == view.seat), None)
        if partner in calls and calls[partner].nomination != target:
            return False
    if not (request and request.dialogue and request.dialogue.kind is DialogueKind.VOTE
            and request.dialogue.to == view.seat and answer and answer.dialogue
            and answer.dialogue.kind is DialogueKind.AGREE and answer.dialogue.to == partner
            and request.nomination == answer.nomination == target):
        return False
    if today[answer.dialogue.reply_to - 1] is not request:
        return False
    reports = records(view.events).get(view.seat, ())
    return not any(c.role is Role.SEER and (
        (c.is_wolf is False and c.target == target)
        or (c.is_wolf and c.target in view.alive and c.target != target)
    ) for c in reports)
