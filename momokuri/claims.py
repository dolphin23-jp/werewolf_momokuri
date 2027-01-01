"""The public CO ledger. Retraction changes current credibility, not history."""

from collections.abc import Iterable

from .events import Claim, Speech
from .roles import Role


NAMES = {
    Role.VILLAGER: "村人", Role.WOLF: "人狼", Role.SEER: "占い師", Role.MEDIUM: "霊能者",
    Role.MADMAN: "狂人", Role.HUNTER: "狩人", Role.FOX: "妖狐", Role.BAT: "蝙蝠",
    Role.NOBLE: "貴族", Role.SLAVE: "奴隷", Role.MAGICIAN: "魔術師", Role.SPY: "スパイ",
}


def render(claim: Claim) -> str:
    name = NAMES[claim.role]
    if claim.retract:
        return f"{name}COを撤回します。"
    if claim.night is None:
        return f"{name}CO"
    prefix = f"{name}CO　{claim.night}日目夜、席{claim.target}"
    if claim.is_wolf is not None:
        return prefix + ("●" if claim.is_wolf else "○")
    if claim.role is Role.HUNTER:
        return prefix + "を護衛した。"
    return prefix + "に蘇生を試した。"


def records(events: Iterable[object]) -> dict[int, tuple[Claim, ...]]:
    ledger: dict[int, list[Claim]] = {}
    for event in events:
        if not isinstance(event, Speech) or event.claim is None:
            continue
        actor, claim = event.actor, event.claim
        if claim.retract:
            ledger.pop(actor, None)
            continue
        if actor not in ledger or ledger[actor][-1].role is not claim.role:
            ledger[actor] = []
        if claim not in ledger[actor]:
            ledger[actor].append(claim)
    return {i: tuple(items) for i, items in ledger.items()}


def active_claims(events: Iterable[object]) -> dict[int, Role]:
    return {i: items[-1].role for i, items in records(events).items()}


def black_reports(events: Iterable[object]) -> dict[int, set[int]]:
    """Who has accused each seat in a currently active seer report?"""
    result: dict[int, set[int]] = {}
    for actor, items in records(events).items():
        for claim in items:
            if claim.role is Role.SEER and claim.is_wolf:
                result.setdefault(claim.target, set()).add(actor)
    return result
