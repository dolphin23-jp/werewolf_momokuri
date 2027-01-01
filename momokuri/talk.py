"""Choose one public role claim or report from a single seat's observations."""

from collections import Counter
from dataclasses import replace
from random import Random

from .claims import Claim, records
from .events import Ability, Action, Ballot, Dawn, Phase, Speech, View, Whisper
from .inference import Contradiction, infer
from .roles import Role


_ABILITY = {
    Role.SEER: Ability.DIVINE, Role.MEDIUM: Ability.MEDIUM,
    Role.HUNTER: Ability.GUARD, Role.MAGICIAN: Ability.REVIVE,
}
_BLUFF_RATE = {Role.MADMAN: 0.85, Role.SPY: 0.55, Role.FOX: 0.25}


def _cover(view, role, seed, threatened, seers):
    if role is Role.WOLF:
        plans = [w.fake_seer for w in view.private if isinstance(w, Whisper) and w.night == 1]
        if plans:
            actor = next((i for i in reversed(plans) if i is not None), None)
        else:
            pack = sorted(i for i, r in view.known_roles if r is Role.WOLF)
            actor = Random(f"pack:{seed}").choice(pack)
        return Role.SEER if view.seat == actor else None

    rng = Random(f"cover:{seed}:{view.seat}")
    if not threatened and rng.random() >= _BLUFF_RATE[role]:
        return None
    if view.variant != "A" and (seers >= 2 or rng.random() < 0.35):
        return Role.MEDIUM
    return Role.SEER


def _unreported(view, role, reported):
    """Find the earliest opportunity to act, including before death or revival."""
    alive = set(range(10))
    executed = None
    for event in view.events:
        if isinstance(event, Ballot) and event.executed is not None:
            executed = event.executed
            alive.remove(executed)
        elif isinstance(event, Dawn):
            night = event.day - 1
            if view.seat in alive and night not in reported:
                if role is Role.SEER:
                    return night, sorted(alive - {view.seat})
                if executed is not None:
                    return night, [executed]
            alive.difference_update(event.missing)
            if event.revived is not None:
                alive.add(event.revived)
            executed = None
    return None, []


def _bluff(view, role, history, seed):
    """Test the cover against public facts, with no actual private orders."""
    if role not in (Role.SEER, Role.MEDIUM):
        return None
    night, targets = _unreported(view, role, {c.night for c in history})
    if night is None and history:
        return None
    ability = _ABILITY[role]
    orders = tuple(Action(c.night, ability, c.target, c.is_wolf)
                   for c in history if c.night is not None)
    cover = replace(view, known_roles=((view.seat, role),), private=orders)

    def plausible(extra=()):
        try:
            infer(replace(cover, private=orders + extra), use_claims=False)
            return True
        except Contradiction:
            return False

    if not plausible():
        return Claim(role, retract=True) if history else None
    if night is None:
        return Claim(role)

    rng = Random(f"report:{seed}:{view.seat}:{night}")
    allies = {i for i, card in view.known_roles if card is Role.WOLF}
    tested = {c.target for c in history}
    rng.shuffle(targets)
    # Prefer a fresh, living target. Sometimes give a known ally a white result.
    defend = rng.random() < 0.35
    targets.sort(key=lambda i: (i in tested, i not in view.alive, defend and i not in allies))
    for target in targets:
        black = target not in allies and rng.random() < (0.25 if night == 1 else 0.45)
        for result in (black, not black):
            if plausible((Action(night, ability, target, result),)):
                return Claim(role, night, target, result)
    return None


def propose_claim(view: View, *, seed: int = 0) -> Claim | None:
    """Emit one new claim at a time. An explicit withdrawal ends the story."""
    if not isinstance(view, View) or view.seat is None or type(seed) is not int:
        raise ValueError("a seat-specific View and an integer seed are required")
    seat = view.seat
    if view.phase is not Phase.DAY or seat not in view.alive:
        return None
    role = dict(view.known_roles)[seat]
    ledger = records(view.events)
    history = ledger.pop(seat, ())
    if not history and any(isinstance(e, Speech) and e.actor == seat and e.claim
                           and e.claim.retract for e in view.events):
        return None
    others = Counter(claims[-1].role for claims in ledger.values())
    pressure = {c.target for claims in ledger.values() for c in claims if c.is_wolf}
    nominations = {(e.actor, e.nomination) for e in view.events
                   if isinstance(e, Speech) and e.day == view.day and e.nomination is not None}
    pressure.update(i for i, n in Counter(i for _, i in nominations).items() if n >= 2)

    if role is Role.WOLF or role in _BLUFF_RATE:
        cover = history[-1].role if history else _cover(
            view, role, seed, seat in pressure, others[Role.SEER],
        )
        return _bluff(view, cover, history, seed) if cover else None

    if role is Role.VILLAGER or (history and history[-1].role is not role):
        return None
    reported = {c.night for c in history}
    pending = [a for a in view.private if isinstance(a, Action)
               and a.ability is _ABILITY.get(role) and a.night not in reported]
    capacity = 2 if (role is Role.HUNTER and view.variant == "F") else 1
    reveal = seat in pressure or others[role] >= capacity
    if role is Role.SEER:
        # Without a hunter in B, hide an uneventful first white until challenged.
        reveal |= view.variant != "B" or view.day >= 3
        reveal |= any(a.is_wolf or a.target in pressure for a in pending)
    elif role is Role.MEDIUM:
        reveal |= bool(pending)
    elif role in (Role.HUNTER, Role.MAGICIAN):
        reveal |= len(view.alive) <= 5 and bool(pending)
        if role is Role.MAGICIAN:
            reveal |= any(isinstance(e, Dawn) and e.revived is not None for e in view.events)
    elif role in (Role.BAT, Role.NOBLE):
        reveal |= len(view.alive) <= 5 or seat == 0
    if not (history or reveal):
        return None
    if pending:
        action = pending[0]
        return Claim(role, action.night, action.target, action.is_wolf)
    return None if history else Claim(role)


def propose_nomination(view: View) -> tuple[int, str] | None:
    """React to readings once per day. A proposal is not a binding vote."""
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    seat = view.seat
    if view.phase is not Phase.DAY or seat not in view.alive:
        return None
    nominations = {e.actor: e.nomination for e in view.events if isinstance(e, Speech)
                   and e.day == view.day and e.nomination is not None}
    if seat in nominations:
        return None
    known = dict(view.known_roles)
    allies = {i for i, r in known.items() if r is Role.WOLF}
    targets = view.alive - {seat} - allies
    pressure = Counter(nominations.values())
    if (0 in targets and view.variant != "B" and known[seat] not in (Role.FOX, Role.BAT)
            and pressure[0] < 2 and any(isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing
                                        for e in view.events)):
        return 0, "初夜の襲撃先は席0固定。生きていた席0が狐だよ。先に吊ろう。"
    ledger = records(view.events)
    reads = {c.target: c.is_wolf for c in ledger.pop(seat, ()) if c.is_wolf is not None}
    reports = [(actor, c) for actor, history in ledger.items()
               for c in history if c.is_wolf is not None]
    for actor, claim in reports:
        if actor in targets and claim.target == seat and claim.is_wolf:
            return actor, f"私に●を出した席{actor}は偽だよ。今日はここを吊りたい。"
    for target, black in reads.items():
        if black and target in targets:
            if view.day >= 3 and known[seat] is Role.SEER:
                belief = infer(view)
                if (belief.living_counts(Role.WOLF).get(1, 0) > 0.7
                        and belief.living_counts(Role.FOX).get(1, 0) > 0.7):
                    suspects = sorted(targets - reads.keys())
                    if not suspects:
                        return None
                    fox = max(suspects, key=lambda i: belief.probability({i: Role.FOX}))
                    return fox, f"席{target}が最後の狼なら狐勝ちが怖い。先に席{fox}を疑うよ。"
            return target, f"私の●の席{target}を吊りたい。"
    for actor, claim in reports:
        if actor in targets and reads.get(claim.target) is not None and (
            reads[claim.target] != claim.is_wolf
        ):
            return actor, f"席{claim.target}の判定が私と逆だね。席{actor}に投票したい。"

    # A bystander can endorse a credible black report. Limit repetitions,
    # and avoid encouraging a village win when playing for the wolves.
    if known[seat] in (Role.WOLF, Role.MADMAN, Role.SPY):
        return None
    candidates = [c.target for _, c in reports if c.is_wolf and c.target in targets
                  and c.target not in reads and pressure[c.target] < 2]
    if candidates:
        belief = infer(view)
        chances = {i: belief.probability({i: Role.WOLF}) for i in candidates}
        target = max(chances, key=chances.get)
        if chances[target] > 0.45:
            return target, f"●が出た席{target}を疑っているよ。投票候補にしたい。"
    return None
