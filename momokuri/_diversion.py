"""Choose a public dispute to exploit without publishing the private motive."""

from collections import Counter
from itertools import combinations

from ._plan import Plan, Tactic
from ._tactics import MIN_CREDIBILITY
from .claims import records
from .events import Phase, Speech, View
from .inference import Belief
from .perspective import perspective
from .positions import targets_by_actor
from .roles import Role
from .votes import describe


def diversion(view: View, belief: Belief, eligible: frozenset[int]) -> Plan | None:
    seat = view.seat
    known = dict(view.known_roles)
    role = known.get(seat)
    if (view.phase is not Phase.DAY or seat not in view.alive
            or role not in (Role.MADMAN, Role.SPY, Role.FOX)):
        return None
    today = [e for e in view.events if isinstance(e, Speech) and e.day == view.day]
    nominations = targets_by_actor(today, view.day)
    if seat in nominations:
        return None

    ledger = records(view.events)
    own = ledger.pop(seat, ())
    if any(c.is_wolf and c.target in view.alive for c in own):
        return None  # Keep the speaker's outstanding black ahead of a diversion.
    pressure = Counter(nominations.values())
    whites = {c.target for c in own if c.is_wolf is False}
    others = view.alive - {seat}
    targets = {i for i in others & eligible if i not in whites
               and known.get(i) is not Role.WOLF and pressure[i] < 2}
    if not targets:
        return None

    wolf = {i: belief.probability({i: Role.WOLF}) for i in others}
    trust = belief.credibility()
    seers = {i: reports for i, reports in ledger.items()
             if i in others and reports[0].role is Role.SEER}
    fox = role is Role.FOX
    hold = max(sorted(others), key=wolf.get)
    board = perspective(view)
    if fox:
        exposed = board.pressure[seat] >= 1.6 or pressure[seat] or any(c.target == seat and c.is_wolf
                                        for reports in seers.values() for c in reports)
        watched = any(trust.get(i, 0) >= MIN_CREDIBILITY for i in seers)
        if wolf[hold] < 0.45 or not (exposed or watched):
            return None

    risks = belief.execution_risks()
    best_finish = max(risks[i].fox_win for i in others)
    past = [e.text for e in view.events if isinstance(e, Speech)
            and (e.actor == seat or e.day == view.day)]
    options = []

    def consider(actor, opponent, text, *, conflict=False, reason=None):
        if actor not in targets or wolf[actor] >= 0.4 or any(t.endswith(text) for t in past):
            return
        finish = risks[actor].fox_win
        if fox:
            # Executing the last wolf or bringing the wolves to parity wins now.
            if finish + 0.05 < best_finish:
                return
        elif finish >= 0.5:
            return
        score = (finish if fox else -finish) - wolf[actor] + 0.5 * wolf.get(opponent, 0)
        score += 0.25 * trust.get(actor, 0) + 0.3 * conflict
        # A plausible alternative needs support from *other* voters. A
        # credible seer, while dangerous to us, is also harder to dislodge.
        backing = board.pressure[actor] - board.observer(seat).votes[actor]
        score += 0.3 * min(1.5, backing) - 0.2 * (board.trust[actor] or 0)
        if opponent in view.alive:
            score += 0.2 * board.observer(actor).votes[opponent] * wolf.get(opponent, 0)
        focus = hold if fox and wolf.get(opponent, 0) < 0.45 else opponent
        options.append((score, Plan(actor, text, tactic=Tactic.DECOY if fox else Tactic.SPLIT,
                                    focus=focus, reason=reason)))

    sole_seer = bool(own) and own[0].role is Role.SEER and view.variant != "A"
    for actor, reports in seers.items():
        for claim in reports:
            other = claim.target
            if claim.is_wolf and other in view.alive:
                if sole_seer:
                    text = f"占い師は私だよ。席{other}に●を出した席{actor}は騙りだから吊りたい。"
                else:
                    text = f"席{actor}が席{other}に出した●は信じきれない。席{actor}を先に吊りたい。"
                consider(actor, other, text)

    # Two seers can both be genuine in A. Opposing reports on one seat cannot.
    for left, right in combinations(() if sole_seer else seers, 2):
        disputed = {a.target for a in seers[left] for b in seers[right]
                    if a.target is not None and a.target == b.target and a.is_wolf != b.is_wolf}
        for subject in sorted(disputed):
            for actor, rival in ((left, right), (right, left)):
                consider(actor, rival, f"席{subject}の判定が割れたね。"
                         f"席{rival}と席{actor}なら、私は席{actor}を吊りたい。", conflict=True)

    for actor, other in nominations.items():
        if other == seat or nominations.get(other) == actor or wolf.get(other, 0) >= 0.45:
            consider(actor, other, f"席{other}を推してる席{actor}の誘導が気になる。"
                     f"私は席{actor}に入れたい。")

    cited = {e.reason.actor for e in today if e.reason}
    for reason in belief.vote_reasons:
        if len(cited) >= 2 or reason.day != view.day - 1 or reason.actor in cited:
            continue
        other = reason.other if reason.other is not None else reason.target
        consider(reason.actor, other, describe(reason, view.events), reason=reason)

    return max(options, key=lambda item: item[0])[1] if options else None
