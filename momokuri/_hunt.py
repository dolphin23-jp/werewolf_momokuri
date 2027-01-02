"""Night strategy from a wolf's own orders and the public record."""
from collections import Counter
from random import Random

from .claims import records
from .events import Ability, Action, Dawn, View
from .roles import Role


def failed_targets(view: View) -> Counter:
    """Count fruitless attacks since the most recent visible death or exit.

    A silent dawn is compatible with both protection and a fox. A wolf
    returning in C does not know the pack's orders during its absence.
    """
    orders = {a.night: a.target for a in view.private
              if isinstance(a, Action) and a.ability is Ability.ATTACK}
    failed = Counter()
    for dawn in reversed(view.events):
        if isinstance(dawn, Dawn):
            night = dawn.day - 1
            if dawn.missing or night < 2 or night not in orders:
                break
            failed[orders[night]] += 1
    return failed


def hunt(view, belief, board):
    """Estimate the value of removing a threat before tomorrow's disclosures."""
    failures = failed_targets(view)
    hunters = sum(n * p for n, p in belief.living_counts(Role.HUNTER).items())
    pack = {i for i, r in view.known_roles if r is Role.WOLF and i in view.alive}
    ledger = records(view.events)
    named = {i for i, cs in ledger.items() if i in view.alive and cs[-1].role is Role.SEER}
    signals = {}
    for i in sorted(view.alive - pack):
        p = belief.distribution(i)
        danger = sum(board.observer(i).votes[w] for w in pack)
        helper = p[Role.MADMAN] + p[Role.SPY]
        # A hunter cannot protect themself. A second hunter in F can.
        guards = max(0., hunters - p[Role.HUNTER])
        trust = board.trust[i] or 0.
        cover = min(.92, guards * (.08 + .36 * trust + .18 * (i in named)))
        if failures[i]:
            cover = min(.96, cover + min(.60, guards * .32 * failures[i]))
        unseen = pack - {c.target for c in ledger.get(i, ()) if c.role is Role.SEER}
        discovery = p[Role.SEER] * len(unseen) / len(pack)
        # Weigh opportunity cost even when the shot is likely to be guarded.
        value = ((1 - cover) * (.60 * discovery + .35 * danger + .60 * p[Role.HUNTER])
                 - .52 * cover - .85 * p[Role.FOX] - .50 * helper)
        notes = [f"席{i}の護衛を受ける目安{cover:.0%}、狩人の見込み{p[Role.HUNTER]:.0%}、"
                 f"狐の見込み{p[Role.FOX]:.0%}。"]
        if failures[i]:
            notes.append(f"死体なしの夜に{failures[i]}回狙った。連続護衛と狐を警戒。")
        if discovery > .20:
            notes.append("残すと新しい●が出る危険がある。")
        signals[i] = value, "".join(notes)
    return signals


def shared_attack(shortlists, seed, day):
    """Only ranks actually communicated in the two private messages are available."""
    bids = Counter()
    for picks in shortlists.values():
        for target, points in zip(picks, (2, 1)):
            bids[target] += points
    top = max(bids.values())
    return Random(f"hunt:{seed}:{day}").choice(sorted(i for i in bids if bids[i] == top))


def joint_attack(attacks, seed, day):
    """Combine only the two bids each wolf shares. Do not inspect other orders."""
    bids = Counter()
    for decision in attacks.values():
        for rank, choice in enumerate(decision.ranking[:2]):
            bids[choice.target] += (1 if rank == 0 else .45) + .50 * choice.win
    highest = max(bids.values())
    tied = sorted(i for i, score in bids.items() if score == highest)
    return Random(f"hunt:{seed}:{day}").choice(tied)
