"""Play out a disclosure proposal using public observations only.

These deductions are conditional on honest participation by the village.
They never change the game rules, reveal hidden actions or overwrite infer().
"""
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, product

from .adaptation import explanation, scan_order, trends, weighted
from ._finish import finish
from ._policy import policy, Village
from ._testimony import testimony
from .claims import records
from .discovery import TOWN, opening_search
from .events import Ballot, Dawn, Phase, Speech
from .inference import infer
from .outcome import winning_side, Side
from .roles import Role as R
from .reports import overview
from .research import study
from .version import discovery, research


def active(view):
    if not (discovery.get() and view.variant == "F" and view.day >= 2
            and view.phase is not Phase.ENDED and any(
                isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing for e in view.events)):
        return False
    # Only individual role declarations have a native CO in the game.
    return all(len(group) == 1 for group in opening_search()[0].groups)


def invitation():
    plans = opening_search()
    best = plans[0]
    return (f"席0が生きてる。役欠けはないね。村人も含めて全員COしよう。"
            f"村側が正直に出れば、狼の組は最大{plans[-1].worst_pairs}通りから"
            f"{best.worst_pairs}通りに絞れるよ。")


@dataclass(frozen=True)
class Council:
    pairs: int
    cleared: tuple[int, ...]
    target: int | None
    testers: tuple[int, ...]
    seers: tuple[int, ...]
    guards: tuple[tuple[int, int], ...]
    reason: str
    scan: tuple[int, int] | None = None
    depth: int = 0
    branches: int = 0
    inspections: tuple = ()
    trial: dict | None = None

    def ballot_target(self, seat, alive, round_no):
        """The public plan applies only to eligible first-ballot voters."""
        if round_no == 1 and self.target in alive and seat != self.target:
            return self.target
        return None

    def night_targets(self, role, seat, others):
        """Legal candidates for the holder of one card, without any other cards."""
        if role is R.HUNTER:
            t = dict(self.guards).get(seat)
            return frozenset({t}) if t in others else None
        if role is R.SEER:
            t = dict(self.inspections).get(seat)
            if t is None and self.scan and self.scan[0] == seat:
                t = self.scan[1]
            if t in others:
                return frozenset({t})
            if 0 in others and self.testers:
                return frozenset({0}) if seat in self.testers else frozenset(others) - {0}
        return None

    def message(self):
        def seats(group):
            return "・".join(f"席{i}" for i in group)
        text = f"村側が申告と指示を守れば、狼の組は{self.pairs}通り。"
        if self.cleared:
            text += seats(self.cleared) + "は村側。"
        text += self.reason
        if self.target is not None:
            text += f"席{self.target}を吊る案だよ。"
        if self.testers:
            text += seats(self.testers) + "だけ席0を占って。"
            if len(self.seers) > 1:
                text += "ほかの占い候補は別の人を。"
        for i, t in self.inspections:
            if t != 0:
                text += f"席{i}は席{t}を占って。"
        if self.scan:
            text += f"席{self.scan[0]}は席{self.scan[1]}を占って。"
        if self.guards:
            text += "護衛案は" + "、".join(f"席{i}→席{t}" for i, t in self.guards) + "。"
        return text


def _worlds(public):
    ledger = records(public.events)
    ledger.pop(0, None)  # The exposed fox cannot invalidate the other nine declarations.
    if set(ledger) != set(range(1, 10)) or any(cs[-1].role not in TOWN for cs in ledger.values()):
        return ()
    # Reuse the engine's exact constraints for deaths, escapes, parity and
    # feasible testimony. No private reports or probabilistic social weights.
    facts = infer(public, use_claims=False, use_votes=False, use_rebuttals=False)
    idx, bits = facts._index, facts._possible
    _, support = testimony(idx, public)
    for seat in ledger:
        bits &= (support[seat] | idx.mask(seat, R.WOLF)
                 | idx.mask(seat, R.SPY) | idx.mask(seat, R.MADMAN))
    if public.rules.spy_rate == 0:
        bits &= ~idx.spy
    elif public.rules.spy_rate == 1:
        bits &= idx.spy
    worlds = []
    while bits:
        low = bits & -bits
        worlds.append(idx.roster(low.bit_length()-1))
        bits ^= low
    # Reconstruct orders at each dusk from that public prefix, never from
    # the actual night's choices. A human is free to ignore the proposal.
    alive = frozenset(range(10))
    for pos, event in enumerate(public.events):
        if isinstance(event, Ballot) and event.executed is not None:
            alive -= {event.executed}
        if not isinstance(event, Dawn):
            continue
        if event.day > 2:
            dusk = replace(public, day=event.day-1, phase=Phase.NIGHT, alive=alive,
                           events=public.events[:pos])
            previous = _plan(dusk, policy.get(), trends.get(), research.get())
            if previous:
                missing = set(event.missing)
                def consistent(w):
                    seer = w.index(R.SEER)
                    if previous.testers and seer != public.participant:
                        if (seer in previous.testers) != (0 in missing):
                            return False
                    # An apparent casualty could be a departing spy.
                    return not any(i != public.participant and w[i] is R.HUNTER
                                   and t in missing and w[t] is not R.SPY
                                   for i, t in previous.guards)
                worlds = [w for w in worlds if consistent(w)]
        alive -= set(event.missing)
    return tuple(worlds)


def _test(worlds, alive):
    """Partition candidate seers by observable death of the known fox.
    Prefer a unique witness in the death branch, then a balanced split."""
    seers = tuple(sorted({w.index(R.SEER) for w in worlds} & alive))
    if 0 not in alive or not seers:
        return (), seers
    counts = Counter(w.index(R.SEER) for w in worlds)
    def value(group):
        yes = sum(counts[i] for i in group)
        return len(group) == 1, min(yes, len(worlds)-yes), -len(group)
    return max((g for n in range(1, len(seers)+1) for g in combinations(seers, n)),
               key=value), seers


def _guard(worlds, alive):
    """Try all assignments to surviving power candidates. Only real guards
    in each possible world can protect anyone. Duplicate protection counts once."""
    weights = {R.SEER: 3, R.HUNTER: 2, R.MEDIUM: 1}
    hunters = tuple(sorted(i for i in alive if any(w[i] is R.HUNTER for w in worlds)))
    targets = {i for i in alive if any(w[i] in weights for w in worlds)}
    if not hunters or not targets:
        return ()
    choices = [sorted(targets - {i} or alive - {i, 0}) for i in hunters]
    if not all(choices):
        return ()
    # Collapse worlds identical for this decision before enumerating orders.
    cases = Counter((tuple(j for j, i in enumerate(hunters) if w[i] is R.HUNTER),
                     tuple(weights.get(role, 0) for role in w)) for w in worlds)
    def value(picks):
        worst, total = 100, 0
        for (real, values), count in cases.items():
            benefit = sum(values[i] for i in {picks[j] for j in real})
            worst = min(worst, benefit)
            total += count * benefit
        return worst, total
    return tuple(zip(hunters, max(product(*choices), key=value)))


def _vote(worlds, alive, weights=Village()):
    """Favor removing infiltrators while preserving power roles and the fox test."""
    n = len(worlds)
    counts = {i: Counter(w[i] for w in worlds) for i in alive}
    cleared = tuple(sorted(i for i, c in counts.items() if set(c) <= set(TOWN)))
    def value(i):
        c = counts[i]
        danger = 0
        if 0 in alive and i != 0:
            for w in worlds:
                remaining = sum(w[j] is R.WOLF for j in alive - {i})
                danger += winning_side(len(alive)-1, remaining, 1) is Side.FOX
        # If no seer survives, a confirmed fox needs a ballot.
        if i == 0:
            can_test = sum(w.index(R.SEER) in alive for w in worlds)
            return n - can_test
        return (weights.wolf*c[R.WOLF] + weights.helper*(c[R.MADMAN] + c[R.SPY])
                - weights.hunter*c[R.HUNTER] - weights.seer*c[R.SEER] - 6*danger)
    target = max(sorted(alive - set(cleared)), key=value)
    if target == 0:
        reason = "狐を残す危険を避けたい。"
    else:
        reason = f"席{target}は{n}通りの内訳のうち{counts[target][R.WOLF]}通りで狼。"
    return target, cleared, reason


def public_view(view):
    # Votes are already public when a night starts. A sealed vote and
    # non-claim dialogue cannot enter this cache key.
    events = tuple(e for e in view.events if isinstance(e, (Dawn, Ballot))
                   or isinstance(e, Speech) and e.claim)
    return replace(view, events=events, seat=None, known_roles=(), private=(),
                   own_vote=None, vote_memory=(), requested_silence=False,
                   minutes=0, round=0)


def council(view):
    return _plan(public_view(view), policy.get(), trends.get(), research.get()) if active(view) else None


@lru_cache(maxsize=32)
def _plan(public, mode, model, explore):
    worlds = _worlds(public)
    if not worlds:
        return None
    alive = public.alive
    masses = None
    if model and model.adapt_village:
        masses = weighted(worlds, public.events, model)
    weights = mode.village if mode else Village()
    target, cleared, reason = _vote(worlds, alive, weights)
    if masses and min(masses) != max(masses):
        # Only the fallback vote sees the bias. Deaths, certificates, cleared
        # seats and pair counts always use the full unweighted hypotheses.
        biased = tuple(w for w, m in zip(worlds, masses) for _ in range(m))
        target, _, reason = _vote(biased, alive, weights)
        if target:
            share = sum(w[target] is R.WOLF for w in biased) / len(biased)
            helper = sum(w[target] in (R.SPY, R.MADMAN) for w in biased) / len(biased)
            reason = (explanation(model) + f"傾向を加味すると席{target}は狼{share:.0%}、"
                      f"狂人かスパイ{helper:.0%}の見立てだよ。")
    night = public.phase is Phase.NIGHT
    line = finish(worlds, alive, night=night) if mode else None
    if line and not night:
        target = line.target
        reason = f"村側が票を合わせれば、どの襲撃でも投票{line.ballots}回以内に勝てる。"
    elif line:
        target = None
        reason = "今夜の護衛と占いから詰みを狙おう。"
    # During discussion, plan for the proposed execution. At dusk recompute
    # from the actual ballot, never give a dead seat an order.
    dusk = alive if public.phase is Phase.NIGHT else alive - {target}
    testers, seers = _test(worlds, dusk)
    guards = line.guards if line else _guard(worlds, dusk)
    pairs = len({tuple(i for i, r in enumerate(w) if r is R.WOLF) for w in worlds})
    scan = line.scan if line else None
    if not line and masses:
        scan = scan_order(worlds, masses, dusk)
    fallback = Council(pairs, cleared, target, testers, seers, guards, reason,
                       scan, line.ballots if line else 0, line.branches if line else 0)
    if not (explore and mode):
        return fallback
    if night:
        # Follow the public order only if that exact execution went through.
        last = public.events[-1]
        if isinstance(last, Ballot) and last.executed is not None:
            before = replace(public, events=public.events[:-1], phase=Phase.VOTING,
                             alive=alive | {last.executed})
            plan = _plan(before, mode, model, explore)
            if plan and plan.target == last.executed and plan.trial and plan.trial["adopted"]:
                return replace(plan, target=None, reason="昼の指定を続けよう。")
        return fallback
    result = study("F", worlds, alive, day=public.day, rules=public.rules,
                   preferred=(target,), width=3, beam=12 if len(worlds) <= 24 else 3)
    if (public.day == 2 and len(worlds) <= 12 and not result.proven
            and any(all(w[i] is R.WOLF for w in worlds) for i in alive)
            and any(all(w[i] is R.SEER for w in worlds) for i in alive)):
        extended = study("F", worlds, alive, day=public.day, rules=public.rules,
                         depth=3, width=3, beam=2)
        if extended.proven:
            result = extended
    order = result.order
    # Keep longer existing proofs. Do not displace the learned opening merely
    # because a different vote scores well on a partial set of deals.
    adopt = (not line and (result.proven or (
        order.vote == target and bool(result.covered) and not result.danger)))
    trial = dict(overview(result), adopted=bool(adopt))
    if not adopt:
        return replace(fallback, trial=trial)
    testers = tuple(i for i, t in order.scans if t == 0)
    reason = (f"村の票合わせと結果報告で、どの襲撃でも投票{result.ballots}回以内に勝てる。"
              if result.proven else
              f"処刑と夜の指定を{result.tried}案比べたよ。投票2回で全ての襲撃に勝てる内訳は"
              f"{len(result.covered)}/{result.total}通り。")
    return Council(pairs, cleared, order.vote, testers, tuple(i for i, _ in order.scans),
                   order.guards, reason, None, result.ballots if result.proven else 0,
                   len(result.branches), order.scans, trial)


def address(game, order, *, opening, participant=None):
    """One public invitation and one public summary, on the ordinary clock."""
    v = replace(game.view(), participant=participant)
    if not active(v):
        return False
    speaker = next((i for i in order if i != 0), None)
    if speaker is None:
        return False
    if opening:
        if v.day != 2:
            return False
        text = invitation()
    else:
        plan = council(v)
        if not plan:
            return False
        speaker = next((i for i in order if i in plan.cleared),
                       next((i for i in order if i not in (0, plan.target)), speaker))
        text = plan.message()
    if any(isinstance(e, Speech) and e.day == v.day and e.text == text for e in v.events):
        return False
    game.speak(speaker, text)
    return True
