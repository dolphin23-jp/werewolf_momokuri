"""Choose one move using only the acting seat's view and its own hypotheses."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum, auto
from math import sqrt
from random import Random

from ._forecast import Forecast, Signals, Suspects
from ._tactics import FoxPlan, fox_plan
from ._wolf import accused_partner, staged_votes
from .claims import records
from .events import Phase, View
from .inference import Belief, Evidence, ExecutionRisk, infer
from .intents import IntentRead
from .lines import LineRead
from .outcome import Preference
from .roles import Role


class Move(StrEnum):
    VOTE = auto()
    ATTACK = auto()
    DIVINE = auto()
    GUARD = auto()
    REVIVE = auto()
    DEPART = auto()


@dataclass(frozen=True)
class Option:
    """Fractions of hypothetical continuations, including any unfinished runs."""

    target: int | None
    win: float
    draw: float
    team: float
    loss: float
    unfinished: float
    priority: float


@dataclass(frozen=True)
class Decision:
    kind: Move
    ranking: tuple[Option, ...]
    samples: int
    rosters: int
    criterion: str
    risks: tuple[tuple[int, ExecutionRisk], ...] = ()
    credibility: tuple[tuple[int, float], ...] = ()
    plan: FoxPlan | None = None
    intents: tuple[IntentRead, ...] = ()
    lines: tuple[LineRead, ...] = ()

    @property
    def target(self) -> int | None:
        return self.ranking[0].target


def _options(view: View, role: Role) -> tuple[Move, list[int | None]] | None:
    if view.phase in (Phase.DAY, Phase.VOTING):
        if view.own_vote is None:
            return Move.VOTE, sorted(view.alive - {view.seat})
    elif view.phase is Phase.NIGHT:
        if role is Role.WOLF:
            wolves = {i for i, card in view.known_roles if card is Role.WOLF}
            return Move.ATTACK, [0] if view.day == 1 else sorted(view.alive - wolves)
        if role is Role.SEER:
            return Move.DIVINE, sorted(view.alive - {view.seat})
        if role is Role.HUNTER and view.day >= 2:
            return Move.GUARD, sorted(view.alive - {view.seat})
        if role is Role.SPY and view.day >= 2:
            return Move.DEPART, [None, view.seat]
        if role is Role.MAGICIAN and view.day >= 3:
            dead = sorted(set(range(10)) - view.alive)
            if dead:
                return Move.REVIVE, dead + ([None] if view.rules.allow_skip_revival else [])
    return None


def _priorities(
    view: View, role: Role, belief: Belief, kind: Move, targets: list[int | None],
    risks: dict[int, ExecutionRisk], plan: FoxPlan | None, trust: dict[int, float],
    declared: int | None = None,
) -> dict[int | None, float]:
    """Tactical preferences for statistically close moves, from this seat alone."""
    fox_alive = belief.living_counts(Role.FOX).get(1, 0)
    partner = accused_partner(view) if kind is Move.VOTE else None
    urgency = sum(risk.last_wolf for risk in risks.values())
    opening = kind is Move.VOTE and view.round == 1
    whites = set()
    if opening:
        whites = {c.target for c in records(view.events).get(view.seat, ())
                  if c.role is Role.SEER and c.is_wolf is False}
    result = {}
    for target in targets:
        if target is None:
            result[target] = 0.0
            continue
        p = belief.distribution(target)
        wolf, fox = p[Role.WOLF], p[Role.FOX]
        helper = p[Role.MADMAN] + p[Role.SPY]
        power = p[Role.SEER] + p[Role.MAGICIAN] + p[Role.HUNTER] + 0.5 * p[Role.MEDIUM]
        if kind is Move.DIVINE:
            # An uncertain reading can be informative even if it comes up white.
            value = fox + wolf * (1 - wolf)
            if view.day == 1 and target == 0:
                value = fox
        elif kind is Move.ATTACK:
            value = power - helper - fox + 0.5 * trust.get(target, 0)
        elif kind is Move.GUARD:
            value = power - wolf - fox - helper + 0.5 * trust.get(target, 0)
        elif kind is Move.REVIVE:
            rate = view.rules.first_revival_rate if target == 0 else view.rules.revival_rate
            value = rate * (1 + power - 2 * (wolf + fox + helper))
        elif kind is Move.DEPART:
            value = 1 - 2 * fox_alive
        elif role in (Role.WOLF, Role.SPY, Role.MADMAN):
            value = fox - wolf + 0.25 * power - risks[target].fox_win
            if target == partner or (role is Role.WOLF and target == declared
                                     and dict(view.known_roles).get(target) is Role.WOLF):
                value += 2.0  # Follow the public sacrifice when the outcomes are close.
        elif role in (Role.BAT, Role.FOX):
            value = wolf
        elif role is Role.SLAVE and p[Role.NOBLE] and len(view.alive) > 3:
            value = 2.0
        else:
            value = wolf + fox * (1 + urgency) - 2 * risks[target].fox_win
        if plan and target == plan.target:
            value += 1.0
        if opening and not plan:
            # A small reputation cost can break a close call, never override
            # the win/draw comparison or force an announced vote in a runoff.
            if target in whites:
                value -= 0.2
            elif target == declared:
                value += 0.2
        result[target] = value
    return result


def _close(
    a: list[Preference | None], b: list[Preference | None], preference: Preference,
    *, errors: float = 1.0,
) -> bool:
    """Is the difference within the specified number of paired standard errors?

    Only simulations where the moves had different results contribute to the
    variance. A move with no observed way to win cannot displace one with a win.
    """
    n = len(a)
    wins, other = a.count(preference), b.count(preference)
    if wins == other:
        return True
    if not wins or not other:
        return False
    changed = sum((x is preference) != (y is preference) for x, y in zip(a, b))
    gap = abs(wins - other)
    return gap <= errors * sqrt(max(0, (n * changed - gap * gap) / (n - 1)))


def _rank(
    results: dict[int | None, list[Preference | None]],
    priorities: dict[int | None, float],
    rng: Random, *, plan: FoxPlan | None = None, declared: int | None = None,
    avoid: int | None = None,
) -> tuple[tuple[Option, ...], str]:
    options = []
    for target, runs in results.items():
        counts = Counter(runs)
        n = len(runs)
        options.append(Option(
            target, counts[Preference.WIN] / n, counts[Preference.DRAW] / n,
            counts[Preference.TEAM] / n, counts[Preference.LOSS] / n,
            counts[None] / n, round(priorities[target], 10),
        ))
    rng.shuffle(options)  # No systematic preference for the lowest seat number.
    options.sort(key=lambda o: (o.win, o.draw, o.team, o.priority), reverse=True)
    # A handful of simulated draws should not trump an exact, large risk
    # of ending the game for the fox. Apply only on the opening ballot,
    # when the alternative is competitive for actual individual wins.
    if plan is not None:
        alternative = next(o for o in options if o.target == plan.target)
        first = options[0]
        if (alternative.win > 0 and first.win - alternative.win <= 0.10
                and _close(results[first.target], results[plan.target], Preference.WIN, errors=2)):
            options.remove(alternative)
            return (alternative, *options), "fox_risk"
    finalists = [o for o in options if avoid is None or o.target != avoid]
    criterion = "forced"
    for outcome in (Preference.WIN, Preference.DRAW, Preference.TEAM):
        if len(finalists) < 2:
            break
        best = max(finalists, key=lambda o: results[o.target].count(outcome))
        finalists = [
            o for o in finalists
            if _close(results[best.target], results[o.target], outcome)
        ]
        criterion = outcome.name.lower()
    if len(finalists) > 1:
        criterion = "priority" if len({o.priority for o in finalists}) > 1 else "tie"
    winner = max(finalists, key=lambda o: o.priority)
    # Pairwise closeness isn't transitive. A third option can eliminate
    # the declared vote even when it ties the eventual winner directly.
    if declared is not None and winner.target != declared and plan is None:
        stated = next(o for o in options if o.target == declared)
        gap = 1 / 16
        if (stated.win > 0 and stated.priority > winner.priority
                and stated.win + gap >= winner.win and stated.draw + gap >= winner.draw
                and stated.team + gap >= winner.team
                and (stated.win >= winner.win or _close(
                    results[declared], results[winner.target], Preference.WIN))):
            winner, criterion = stated, "commitment"
    if avoid is not None and options[0].target == avoid:
        criterion = "staged"
    options.remove(winner)
    return (winner, *options), criterion


def decide(
    view: View, *, seed: int = 0, samples: int = 64, evidence: Iterable[Evidence] = (),
) -> Decision | None:
    """Rank legal actions with matched simulations on sampled, consistent deals.

    A passive seat returns None. A Decision whose target is None deliberately
    skips a revival or stays in the village as the spy.
    """
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    if type(samples) is not int or samples < 1:
        raise ValueError("samples must be a positive integer")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if view.phase is Phase.ENDED or view.seat not in view.alive:
        return None
    role = dict(view.known_roles)[view.seat]
    options = _options(view, role)
    if options is None:
        return None
    kind, targets = options
    belief = infer(view, evidence=evidence)
    trust = belief.credibility()
    risks = belief.execution_risks() if kind is Move.VOTE else {}
    plan = None
    if risks and role not in (Role.FOX, Role.BAT):
        plan = fox_plan(belief, voter=view.seat, risks=risks)
    signals = Signals.from_view(view)
    power_trust = {i: score for i, score in trust.items() if i in signals.powers}
    staging = (staged_votes(view, belief.living_counts(Role.FOX).get(1, 0))
               if kind is Move.VOTE and role is Role.WOLF else frozenset())
    avoid = None
    if view.seat in staging:
        avoid = next(i for i, r in view.known_roles if r is Role.WOLF and i != view.seat)
    declared = None
    if kind is Move.VOTE and view.round == 1 and not plan:
        target = signals.nominations[view.seat]
        if target != avoid and target in targets and (role is Role.FOX or risks[target].fox_win < 0.30):
            declared = target
    priority = _priorities(view, role, belief, kind, targets, risks, plan, power_trust, declared)
    suspects = Suspects(
        frozenset(i for i in view.alive if belief.probability({i: Role.WOLF}) >= 0.8),
        frozenset(i for i in view.alive if belief.probability({i: Role.FOX}) >= 0.8),
        plan, staging,
    )
    rng = Random(f"{seed}:{view.seat}:{view.day}:{view.round}:{kind.value}")
    results = {t: [] for t in targets}
    # Double the paired sample on close calls. In the endgame fewer
    # actions remain, so spend up to one more doubling on the decision.
    budget = 4 * samples if len(view.alive) <= 5 else 2 * samples
    batch = samples
    while True:
        for _ in range(batch):
            roles = belief.sample(rng)
            # Replay the same deal and random stream for each alternative.
            scenario_seed = rng.getrandbits(64)
            for target in targets:
                outcome = Forecast(view, roles, scenario_seed, suspects, signals).play(view, target)
                results[target].append(outcome)
        best = max(results.values(), key=lambda runs: runs.count(Preference.WIN))
        if len(best) >= budget or not any(
            runs != best and _close(best, runs, Preference.WIN) for runs in results.values()
        ):
            break
        batch = len(best)
    ranking, criterion = _rank(results, priority, rng, plan=plan if view.round == 1 else None,
                               declared=declared, avoid=avoid)
    return Decision(kind, ranking, len(results[targets[0]]), belief.count, criterion,
                    tuple(sorted(risks.items())), tuple(sorted(trust.items())), plan, belief.intents, belief.lines)
