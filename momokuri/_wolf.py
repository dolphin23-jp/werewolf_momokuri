"""A wolf's public commitments and the risk of exposing a partner."""

from dataclasses import replace
from random import Random

from ._plan import Plan, Tactic
from .claims import black_reports, records
from .events import Ballot, Dawn, Phase, Speech, View, Whisper
from .inference import infer
from .perspective import perspective
from .roles import Role
from ._rally import rally
from .version import advanced


def _partner(view: View) -> int | None:
    if (view.phase is Phase.ENDED or view.seat not in view.alive
            or dict(view.known_roles).get(view.seat) is not Role.WOLF):
        return None
    return next((i for i, role in view.known_roles
                 if role is Role.WOLF and i != view.seat and i in view.alive), None)


def accused_partner(view: View) -> int | None:
    """Living partner still named black in this wolf's active seer story."""
    partner = _partner(view)
    if partner is not None and _named_black(records(view.events), view.seat, partner):
        return partner
    return None


def _named_black(ledger, actor, partner):
    return next((c.is_wolf for c in reversed(ledger.get(actor, ()))
                 if c.role is Role.SEER and c.target == partner), False)


def agreed_play(view: View) -> Tactic | None:
    """Only a plan shared by both wolves last night can shape today's play."""
    partner = _partner(view)
    if partner is None or view.phase not in (Phase.DAY, Phase.VOTING):
        return None
    pair = {view.seat, partner}
    if any(isinstance(e, Dawn) and e.day == view.day and e.revived in pair for e in view.events):
        return None
    return next((w.play for w in reversed(view.private) if isinstance(w, Whisper)
                 and w.night == view.day - 1 and w.actor in pair and w.play is not None), None)


def _pressure(view, partner):
    # Each voter has one voice. Today's public suggestion supersedes yesterday's
    # final vote. Repeating one's own accusation adds no further pressure.
    audience = view.alive - {view.seat, _partner(view)}
    votes = {}
    for event in view.events:
        if isinstance(event, Ballot) and event.day == view.day - 1:
            votes = dict(event.votes)
        elif isinstance(event, Speech) and event.day == view.day and event.nomination is not None:
            votes[event.actor] = event.nomination
    opponents = {i for i in audience if votes.get(i) == partner}
    accusers = black_reports(view.events).get(partner, set()) & audience
    return opponents, accusers


def safe_to_distance(view: View, *, fox_alive: float | None = None) -> bool:
    """Recheck both speakers' exposure. A real vote also risks a fox win."""
    partner = _partner(view)
    if (partner is None or view.phase not in (Phase.DAY, Phase.VOTING)
            or len(view.alive) < 7 or view.round != 1):
        return False
    if fox_alive is not None and fox_alive >= 0.5:
        return False
    pair = {view.seat, partner}
    ledger = records(view.events)
    for wolf in pair:
        if any((c.is_wolf and c.target in view.alive) or (c.is_wolf is False and c.target in pair)
               for c in ledger.get(wolf, ())):
            return False
        opponents, accusers = _pressure(view, wolf)
        # Even one outsider can turn a staged exchange into a real bandwagon.
        if accusers or opponents:
            return False
    # A discredited claim or yesterday's broken promise can draw votes
    # before the first explicit challenge. Do not count our own theatre.
    observers = [r for r in perspective(view).observers if r.seat not in pair]
    return all(sum(r.votes[i] for r in observers) < 1.6 for i in pair)


def staged_votes(view: View, fox_alive: float) -> frozenset[int]:
    """Which wolves should keep a staged accusation off their real ballot?"""
    play = agreed_play(view)
    if play is None:
        return frozenset()
    pair = {view.seat, _partner(view)}
    # Recheck at the time of each proposal, so a real sacrifice chosen
    # instead of the agreed play remains a sacrifice. Later pressure can
    # cancel a distance vote but cannot change the meaning of a past claim.
    acting = set()
    for n, event in enumerate(view.events):
        if (isinstance(event, Speech) and event.day == view.day
                and event.actor in pair and event.nomination in pair):
            before = replace(view, events=view.events[:n], round=1)
            if safe_to_distance(before):
                acting.add(event.actor)
    if not acting:
        return frozenset()
    hold = set(pair)
    ledger = records(view.events)
    for wolf in pair:
        partner, = pair - {wolf}
        if _named_black(ledger, wolf, partner):
            hold.discard(wolf)
    for wolf in pair - acting:
        # A later genuine black or sacrifice can override the agreement.
        if any(isinstance(e, Speech) and e.day == view.day and e.actor == wolf
               and e.nomination in pair for e in view.events):
            hold.discard(wolf)
    if play is Tactic.DISTANCE and safe_to_distance(view, fox_alive=fox_alive):
        # Only the initiating wolf may follow through on a quiet first ballot.
        hold.difference_update(acting)
    return frozenset(hold)


def _opening(view, partner):
    """Use the same public cues for a one-sided challenge and a staged exchange."""
    for claim in reversed(records(view.events).get(partner, ())):
        if claim.role is Role.SEER and claim.night == view.day - 1:
            return (f"席{partner}、昨夜はどうして席{claim.target}を占ったの？"
                    f"占い先が気になるから、今は席{partner}を疑ってる。")
    for event in reversed(view.events):
        if isinstance(event, Speech) and event.day == view.day and event.actor == partner:
            if event.trust is not None:
                return (f"席{partner}は何が決め手で席{event.trust}を信じたの？"
                        f"私はそこに乗った席{partner}が引っかかる。")
        if isinstance(event, Ballot) and event.day == view.day - 1:
            voted = dict(event.votes).get(partner)
            if voted is not None:
                return (f"昨日の{event.round}回目、席{partner}は席{voted}に入れたよね。"
                        f"あの票が気になる。今日は席{partner}を候補に挙げるよ。")
    lines = (
        f"私は席{partner}が気になる。席{partner}は誰を一番疑ってる？",
        f"まだ迷ってるけど、吊るなら席{partner}かな。みんなはどう見てる？",
        f"今のところ席{partner}に入れたい。本人の考えも聞かせてほしい。",
    )
    return lines[(view.day + view.seat + partner) % len(lines)]


def _distance(view, partner, today):
    play = agreed_play(view)
    if play is None or view.seat in today or not safe_to_distance(view):
        return None
    if partner in today:
        if play is not Tactic.FEUD or today[partner] != view.seat:
            return None
        if (view.day + partner) % 2:
            line = f"席{partner}、私のどこが怪しかった？　私はむしろ席{partner}を疑ってるよ。"
        else:
            line = f"私は席{partner}に入れたい。今のは私に票を集めようとしてるように見えた。"
    else:
        line = _opening(view, partner)
    return Plan(partner, line, tactic=play, focus=partner)


def _at_risk(opponents, accusers):
    voices = len(opponents | accusers)
    return voices >= 3 or (bool(accusers) and voices >= 2)


def _can_lose_partner(view):
    return len(view.alive) > 5 and (
        view.variant == "B" or infer(view).living_counts(Role.FOX).get(1, 0) < 0.5
    )


def partner_reading(view: View, rng: Random) -> tuple[int, bool] | None:
    """Suggest white, black, or no reading on a living partner, pending a cover check."""
    partner = _partner(view)
    if partner is None:
        return None
    opponents, accusers = _pressure(view, partner)

    if advanced.get() and (counter := rally(view)) and counter.threatened == partner:
        return None  # Keep an available rescue open instead of inventing a black.
    # A partner already in danger can lend credibility to the surviving wolf.
    # Keep both votes close to parity, or while the fox probably survives.
    if _at_risk(opponents, accusers):
        return (partner, True) if _can_lose_partner(view) else None

    # Challenge a lone black result or cover a partner gathering votes.
    if accusers or len(opponents) >= 2 or rng.random() < (0.6 if opponents else 0.2):
        return partner, False
    return None


def partner_plan(view: View, eligible: frozenset[int]) -> Plan | None:
    """Redirect pressure or publicly cut ties, without disclosing team knowledge."""
    partner = _partner(view)
    if partner is None:
        return None
    own = records(view.events).get(view.seat, ())
    if accused_partner(view) is not None:
        return Plan(partner, f"私の●の席{partner}を吊りたい。", tactic=Tactic.BUS, focus=partner)
    opponents, accusers = _pressure(view, partner)
    cleared = any(c.role is Role.SEER and c.target == partner and c.is_wolf is False for c in own)
    if (not cleared and _at_risk(opponents, accusers) and _can_lose_partner(view)
            and not any(c.target in view.alive and c.is_wolf for c in own)):
        if accusers:
            line = (f"席{min(accusers)}の●だけなら迷うけど、ほかにも席{partner}を疑う人がいる。"
                    f"私も席{partner}を吊りたい。")
        else:
            line = (f"前の投票と今日の提案で、席{partner}を挙げた人が{len(opponents)}人いる。"
                    f"私も席{partner}に入れるよ。")
        return Plan(partner, line, tactic=Tactic.BUS, focus=partner)
    today = {e.actor: e.nomination for e in view.events if isinstance(e, Speech)
             and e.day == view.day and e.nomination is not None}
    fresh = {i for i in opponents if today.get(i) == partner}
    attackers = (accusers | fresh | (opponents if len(opponents) >= 2 else set())) & eligible
    if not attackers:
        return _distance(view, partner, today)
    if advanced.get() and not cleared and not accusers and len(opponents) == 1:
        # Repeatedly shielding the same partner creates a readable pair.
        if any(isinstance(e, Speech) and e.actor == view.seat and e.day == view.day - 1
               and e.nomination in attackers for e in view.events):
            return None
    board = perspective(view)
    # Among critics prefer one the rest of the table might actually vote out.
    def vulnerability(i):
        others = board.pressure[i] - board.observer(view.seat).votes[i]
        return i in accusers, others + 0.25 * (i in fresh) - (board.trust[i] or 0)

    target = max(sorted(attackers), key=vulnerability)
    if target in accusers:
        opening = f"私が占った席{partner}は○だよ。" if cleared else f"席{partner}への●はまだ信じきれない。"
        line = opening + f"むしろ●を出した席{target}が騙りに見える。今日は席{target}を吊りたい。"
    else:
        action = f"今日、席{partner}を推した" if target in fresh else f"昨日、席{partner}に投票した"
        line = (f"{action}席{target}の方が気になる。"
                f"席{partner}に疑いを集めたいように見えるんだ。")
    return Plan(target, line, tactic=Tactic.DEFEND, focus=partner)
