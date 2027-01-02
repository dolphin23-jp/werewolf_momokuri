"""Choose one move using only the acting seat's view and its own hypotheses."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, asdict, replace
from enum import StrEnum, auto
from math import sqrt
from random import Random

from . import debate, judgment, revision
from ._forecast import Forecast, Signals, Suspects
from ._tactics import FoxPlan, fox_plan
from ._wolf import accused_partner, staged_votes
from .claims import records
from .events import Ability, Action, Phase, Speech, View
from .inference import Belief, Evidence, ExecutionRisk, infer
from .intents import IntentRead
from .lines import LineRead
from .outcome import Preference
from .perspective import Perspective, perspective
from .positions import targets_by_actor
from .roles import Role
from .continuation import Reply
from .version import deliberating, planning, revising, judging, advanced, integrated, legacy, modern
from .relationships import Reading, _understand, recommendations
from ._rally import accepted_request, rally
from ._hunt import hunt
from ._counterplay import raid
from ._council import council
from .discovery import TOWN
from .ballot import declarations, definite, firm, guide, remember, VILLAGE
from .events import VoteMemory
from .social import coalition, temperament, STYLES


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
class Adjustment:
    """A private change to the tactical tie-breaker, not to win probabilities."""

    target: int | None
    code: str
    delta: float
    reason: str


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
    perspective: Perspective | None = None
    adjustments: tuple[Adjustment, ...] = ()
    memory: VoteMemory | None = None
    readings: tuple[Reading, ...] = ()
    pledged: bool = False
    judgments: tuple[judgment.Assessment, ...] = ()
    without_argument_weight: int | None = None
    review: dict | None = None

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


def _personal_vote(view, role, belief, others):
    """Exploit an open invitation to coordinate without access to submitted votes."""
    calls = targets_by_actor(view.events, view.day)
    if not calls:
        return frozenset()
    if role is Role.SLAVE:
        noble = next(i for i, r in view.known_roles if r is Role.NOBLE)
        if (noble in others and noble in calls.values() and len(view.alive) >= 5
                and (len(view.alive) >= 7 or belief.living_counts(Role.WOLF).get(1, 0) >= 0.6)):
            return frozenset({noble})
        return frozenset()
    pack = {i for i, r in view.known_roles if r is Role.WOLF and i in others}
    if len(view.alive) <= 2 * len(pack) + 2:
        return frozenset()  # An early wolf win may strand the spy.
    alternatives = others - pack
    if 0 in alternatives and belief.possible_roles(0) == {Role.FOX}:
        return frozenset({0})
    if any(i not in pack and target in pack for i, target in calls.items()):
        tally = Counter(calls.values())
        # A wolf's declared counter-candidate must have independent support.
        joint = {t for i, t in calls.items() if i in pack and t in alternatives and tally[t] >= 2}
        if joint:
            return frozenset(joint)
    return alternatives


def _focus(view: View, role: Role, kind: Move, belief: Belief) -> frozenset[int]:
    """Prefer effective actions when the actor's hard information settles a choice.

    An empty set leaves every legal option in contention. A sampled probability
    close to one, including a high-weight hypothesis, is never a deduction.
    """
    others = view.alive - {view.seat}
    if kind is Move.DIVINE:
        seen = {a.target for a in view.private if isinstance(a, Action)
                and a.ability is Ability.DIVINE}
        # A cursed fox can return in C. A previous white need not be safe.
        stale = {i for i in seen & others if not belief.allows({i: Role.FOX})}
        if view.day == 1 and view.variant == "B":
            stale.add(0)  # Always non-wolf and there is no fox to curse.
        return others - stale if stale else frozenset()
    if kind is Move.GUARD:
        # Wolves cannot be attacked. An attack never kills a fox, while
        # protection cannot stop a curse. Keep all options if none can help.
        return frozenset(i for i in others
                         if belief.possible_roles(i) - {Role.WOLF, Role.FOX})
    if kind is not Move.VOTE or view.round != 1:
        return frozenset()
    if role is Role.WOLF:
        wolves = {i for i, r in view.known_roles if r is Role.WOLF and i in view.alive}
        if len(view.alive) == 2 * len(wolves) + 1:
            # A live fox here would already have ended the game. The wolves
            # need just one execution, even if they had earlier planned a bus.
            return others - wolves
        return frozenset()
    if role is Role.SPY or (
            role is Role.SLAVE and any(i in others and r is Role.NOBLE
                                       for i, r in view.known_roles)):
        return _personal_vote(view, role, belief, others)
    if role in (Role.MADMAN, Role.BAT, Role.FOX):
        return frozenset()

    # On a completely solved board, shooting at a known human based on a
    # lucky rollout discards the village's information advantage. Preserve
    # alternatives on an unresolved board and on every runoff.
    wolves, foxes = set(), set()
    for i in others:
        possible = belief.possible_roles(i)
        if possible == {Role.WOLF}:
            wolves.add(i)
        elif possible == {Role.FOX}:
            foxes.add(i)
        elif possible & {Role.WOLF, Role.FOX}:
            return frozenset()
    return frozenset(foxes if foxes and len(wolves) == 1 else wolves | foxes)


def _priorities(
    view: View, role: Role, belief: Belief, kind: Move, targets: list[int | None],
    risks: dict[int, ExecutionRisk], plan: FoxPlan | None, trust: dict[int, float],
    board: Perspective, declared: int | None = None,
) -> tuple[dict[int | None, float], tuple[Adjustment, ...]]:
    """Tactical preferences for statistically close moves, from this seat alone."""
    fox_alive = belief.living_counts(Role.FOX).get(1, 0)
    partner = accused_partner(view) if kind is Move.VOTE else None
    urgency = sum(risk.last_wolf for risk in risks.values())
    pack = {i for i, r in view.known_roles if r is Role.WOLF and i in view.alive}
    # Do not treat a player's own public proposal as a second vote.
    own = board.observer(view.seat)
    backing = {i: board.pressure[i] - own.votes[i] for i in view.alive}
    # In particular, a staged argument is not evidence of a hostile outsider.
    protected = pack | {view.seat}
    danger = max(sum(row.votes[i] for row in board.observers if row.seat not in protected)
                 for i in protected)
    guards = (1 - belief.living_counts(Role.HUNTER).get(0, 0)
              if kind is Move.ATTACK and view.day > 1 else 0)
    tracking = hunt(view, belief, board) if advanced.get() and kind is Move.ATTACK and view.day >= 2 else {}
    helpers = (Role.WOLF, Role.SPY, Role.MADMAN)
    if role is Role.MADMAN:
        for i in view.alive:
            danger = max(danger, backing[i] * belief.probability({i: Role.WOLF}))
    adjustments = []
    opening = kind is Move.VOTE and view.round == 1
    whites = set()
    if opening:
        whites = {c.target for c in records(view.events).get(view.seat, ())
                  if c.role is Role.SEER and c.is_wolf is False}
    joint = (coalition(view, belief, risks, board, staged_votes(view, fox_alive) if role is Role.WOLF else ())
             if kind is Move.VOTE and not legacy.get() else {})
    result = {}
    for target in targets:
        if target is None:
            result[target] = 0.0
            continue
        def adjust(code, delta, reason):
            if abs(delta) >= 0.025:
                adjustments.append(Adjustment(target, code, round(delta, 4), reason))

        start = len(adjustments)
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
            if view.day > 1:
                observer = board.observer(target)
                threat = sum(observer.votes[i] for i in pack)
                excess = threat - len(pack) / (len(view.alive) - 1)
                if excess > 0:
                    adjust("threat", 0.75 * excess * (1 - helper),
                           f"席{target}が生存狼に投票する見込みは{threat:.0%}。先に襲う候補。")
                pressure = board.pressure[target]
                if pressure > 1:
                    adjust("exposed", -0.3 * min(2, pressure - 1),
                           f"席{target}には約{pressure:.1f}票が集まりそう。昼の処刑候補として残す。")
                if target in tracking:
                    adjust("hunt", *tracking[target])
                elif board.trust[target] and guards:
                    adjust("guard", -0.32 * board.trust[target] * max(0, guards - p[Role.HUNTER]),
                           f"席{target}の申告は村から信用され、護衛が付きやすい。")
        elif kind is Move.GUARD:
            value = power - wolf - fox - helper + 0.5 * trust.get(target, 0)
        elif kind is Move.REVIVE:
            rate = view.rules.first_revival_rate if target == 0 else view.rules.revival_rate
            value = rate * (1 + power - 2 * (wolf + fox + helper))
        elif kind is Move.DEPART:
            value = 1 - 2 * fox_alive
            if len(view.alive) <= 2 * len(pack) + 3:
                adjust("departure", 0.5 - fox_alive,
                       f"狼と人間が同数に近い。狐の生存見込みは{fox_alive:.0%}。")
        elif role in helpers:
            if advanced.get() and role is Role.MADMAN and wolf >= .38:
                adjust("ally", -.85 * wolf, f"席{target}は狼の見込みが{wolf:.0%}。味方への投票は避けたい。")
            value = fox - wolf + 0.25 * power - risks[target].fox_win
            if target == partner or (role is Role.WOLF and target == declared
                                     and dict(view.known_roles).get(target) is Role.WOLF):
                value += 2.0  # Follow the public sacrifice when the outcomes are close.
            if target not in pack and wolf < 0.4 and risks[target].fox_win < 0.3:
                if danger >= 1.6 and backing[target] >= 0.8:
                    adjust("countervote", 0.42 * min(1.5, backing[target]) * (1 - wolf),
                           f"処刑を避けるため、既に約{backing[target]:.1f}票を見込める席{target}に合わせる。")
                if len(view.alive) == 2 * len(pack) + 1 and role is Role.WOLF:
                    adjust("parity", 1 - fox_alive, f"席{target}を処刑できれば狼と人間が同数になる。")
        elif role is Role.FOX:
            finish = risks[target].fox_win
            value = wolf * 0.35
            adjust("fox_finish", 1.75 * finish,
                   f"席{target}を処刑すると、最後の狼の死亡か狼と人間の同数で即勝利する見込みは{finish:.0%}。")
            if danger > 1.25 and backing[target] >= 0.8:
                adjust("escape", 0.3 * min(1.5, backing[target]),
                       f"自分に約{danger:.1f}票が集まりそう。対抗候補の席{target}へ票を寄せる。")
            if target in trust:
                adjust("seer", 0.6 * trust[target] * p[Role.SEER],
                       f"席{target}が真占いなら、今夜の呪殺を避けたい。")
        elif role is Role.BAT:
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
        if target in joint:
            adjust("coalition", *joint[target])
        if opening and not plan and not legacy.get():
            delta, reason = temperament(view, target, board, belief)
            adjust("style", delta, STYLES[view.seat] + "　" + reason)
        result[target] = value + sum(item.delta for item in adjustments[start:])
    return result, tuple(adjustments)


class _Branches(list):
    """Normal deals followed by counterplay on the very same deals."""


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
    if isinstance(a, _Branches):
        deals = n // 2
        if deals <= 1:
            return False
        diff = [int(x is preference) - int(y is preference) for x, y in zip(a, b)]
        squares = sum((x+y)**2 for x, y in zip(diff[:deals], diff[deals:]))
        gap = abs(wins-other)
        return gap <= errors * sqrt(max(0, (deals*squares-gap*gap)/(deals-1)))
    changed = sum((x is preference) != (y is preference) for x, y in zip(a, b))
    gap = abs(wins - other)
    return gap <= errors * sqrt(max(0, (n * changed - gap * gap) / (n - 1)))


def _needs_more(first, other):
    """Use the spare sampling budget before trusting a lone winning trial."""
    if first == other:
        return False
    if first.count(Preference.WIN) == 1 and not other.count(Preference.WIN):
        return True
    return _close(first, other, Preference.WIN)


def _rank(
    results: dict[int | None, list[Preference | None]],
    priorities: dict[int | None, float],
    rng: Random, *, plan: FoxPlan | None = None, declared: int | None = None,
    avoid: int | None = None, focus: frozenset[int] = frozenset(), promise: bool = False,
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
    finalists = [o for o in options if o.target != avoid or avoid is None]
    if focus:
        finalists = [o for o in finalists if o.target in focus] or finalists
    if plan is not None and any(o.target == plan.target for o in finalists):
        alternative = next(o for o in options if o.target == plan.target)
        first = finalists[0]
        if (alternative.win > 0 and first.win - alternative.win <= 0.10
                and _close(results[first.target], results[plan.target], Preference.WIN, errors=2)):
            options.remove(alternative)
            return (alternative, *options), "fox_risk"
    if declared not in {o.target for o in finalists}:
        declared = None
    # A vote pledge costs credibility to break. Honour a close alternative
    # before comparing small draw counts.
    if promise and declared is not None and len(finalists) > 1:
        stated = next(o for o in finalists if o.target == declared)
        best = finalists[0]
        if (stated.win > 0 and best.win - stated.win <= .125
                and best.draw - stated.draw <= .125
                and _close(results[best.target], results[declared], Preference.WIN)):
            options.remove(stated)
            return (stated, *options), "commitment"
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
        # Compare against the actual winner, not just the best raw win
        # count. One noisy trial shouldn't undo a strongly supported pledge.
        n = len(results[declared])
        if (promise and winner.target != declared and 8 <= n <= 16
                and stated.priority - winner.priority >= .30
                and all(results[winner.target].count(outcome) - results[declared].count(outcome) <= 1
                        for outcome in (Preference.WIN, Preference.DRAW, Preference.TEAM))):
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
    focus = _focus(view, role, kind, belief)
    trust = belief.credibility()
    risks = belief.execution_risks() if kind is Move.VOTE else {}
    plan = None
    advice = guide(view, belief, risks) if risks and integrated.get() else None
    if advice:
        plan = advice.plan
    elif risks and role not in (Role.FOX, Role.BAT):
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
    certain = frozenset()
    promise = False
    if modern.get() and kind is Move.VOTE:
        certain = advice.certain if advice else definite(view, belief, risks, plan)
        if certain:
            focus = certain
        if declared is not None:
            speech = declarations(view).get(view.seat)
            promise = (speech is not None and firm(speech)
                       and not (role in VILLAGE and not belief.possible_roles(declared) & {Role.WOLF, Role.FOX})
                       and not (role in (Role.WOLF, Role.SPY) and dict(view.known_roles).get(declared) is Role.WOLF))
    pledged = bool(advice and view.seat in signals.promises)
    if advice and not pledged and role in VILLAGE:
        declared = None
    review = {} if revising.get() else None
    if revising.get() and kind is Move.VOTE and view.round == 1:
        review["snapshot"] = revision.snapshot(view, belief)
        if deliberating.get():
            from .deliberation import positions_at_vote, reconsidered, outcomes
            review["snapshot"]["cases"] = positions_at_vote(view, belief)
            review["hypotheses"] = list(reconsidered(view, belief))
            review["followup"] = list(outcomes(view))
        if role in VILLAGE and (release := revision.vote_basis(view, view.seat, belief)):
            review["release"] = release + "。投票宣言にこだわらず再検討。"
            promise, declared = False, None
    board = perspective(view)
    readings = _understand(view, belief, board) if advice else ()
    priority, adjustments = _priorities(
        view, role, belief, kind, targets, risks, plan, power_trust, board, declared)
    rows, changes = (), {}
    if readings and role in VILLAGE and view.round == 1 and not (plan or certain or advice.joint is not None):
        if judging.get() and (turns := debate._turns(view)):
            rows = judgment.evaluate(view, belief, debate.routes(view, belief), turns)
            changes = judgment.priorities(rows)
            if revising.get():
                review["premises"] = {str(row.number): [asdict(b) for b in revision.trace(view, row.number)]
                                      for row in rows}
        else:
            changes = debate.adjustment(view, belief)
        for target, amount in changes.items():
            priority[target] += amount
            adjustments += (Adjustment(target, "debate", amount,
                f"議論で示された進行を自分の内訳で再評価。席{target}を先にする利点 {amount:+.3f}。"),)
        advisers = readings
        if revising.get():
            advisers = [r for r in readings if not r.committed or not revision.vote_basis(view, r.other, belief)]
        from .version import skeptical
        if skeptical.get():
            from .motivation import read
            # A public pledge with a competing explanation is not an
            # independent recommendation. Do not penalise its target either.
            advisers = [r for r in advisers if not r.committed or
                        not ((scenario := read(view.events, view.day, r.other)) and scenario.uncertain)]
        for target, amount in recommendations(advisers).items():
            if target in targets and amount:
                priority[target] += amount
                adjustments += (Adjustment(target, "social", amount,
                    f"席{target}を推す人の根拠や過去の行動を考慮。僅差の優先度 {amount:+.3f}。"),)
    counter = rally(view) if advanced.get() and kind is Move.VOTE and not plan else None
    if counter and risks[counter.target].fox_win < .30:
        focus = frozenset({counter.target})
        adjustments += (Adjustment(counter.target, "rally", 0,
            f"席{counter.threatened}に仲間以外の{counter.pressure}人が言及。"
            f"席{counter.target}には元から{len(counter.supporters)}人の支持があり、2票で競える。"),)
    else:
        counter = None
    agreed = (advanced.get() and role is Role.WOLF and declared is not None
              and accepted_request(view, declared))
    if agreed:
        focus = frozenset({declared})
    if advanced.get() and kind is Move.VOTE and role is Role.MADMAN and not plan:
        # Support a likely wolf only when a plausible alternative already
        # has outside backing. Never use another seat's actual card.
        calls = declarations(view)
        joint = {a.target for a in adjustments if a.code == "coalition"}
        supported = {t for t in joint if sum(e.nomination == t for e in calls.values()) >= 2}
        if view.round == 1 and supported and not any(
                c.is_wolf and c.target in view.alive for c in records(view.events).get(view.seat, ())):
            focus = frozenset(supported)
    if advanced.get() and kind is Move.DEPART and view.day == 2:
        wolves = sum(r is Role.WOLF and i in view.alive for i, r in view.known_roles)
        # A departure and a successful attack remove at most two humans.
        # Keep a known ally's vote when parity tonight is out of reach.
        if len(view.alive) > 2 * wolves + 2:
            focus = frozenset({None})
            adjustments += (Adjustment(None, "stay", 0,
                "今夜の離脱と襲撃だけでは狼勝ちに届かない。明日の投票に参加し、次の夜に再判断する。"),)
    attack = raid(view) if kind is Move.ATTACK else None
    if attack:
        victim, covered, total, candidates = attack
        focus = frozenset({victim})
        adjustments += (Adjustment(victim, "counter_raid", 0,
            f"護衛指定から襲撃先を{candidates}人比較。席{victim}が守られる内訳は{total}通り中{covered}通り。"),)
    protocol = None
    if role in TOWN and (joint := council(view)):
        if kind is Move.VOTE and view.round == 1 and (advice.joint if advice else joint.target) in targets:
            protocol = frozenset({joint.target})
            plan = None
            certain = frozenset()
        elif kind in (Move.DIVINE, Move.GUARD):
            protocol = joint.night_targets(role, view.seat, targets)
        if protocol:
            focus = protocol
    agreement = None
    if integrated.get() and not protocol and kind in (Move.DIVINE, Move.GUARD, Move.REVIVE):
        from .dialogue import requested_target
        agreement = requested_target(view, Ability(kind.value))
        if (revising.get() and agreement in targets and focus and agreement not in focus
                and kind in (Move.GUARD, Move.DIVINE)):
            review["release"] = f"席{agreement}への約束を再検討。" + (
                "護衛しても襲撃死を防げない。" if kind is Move.GUARD else "判定済みで呪殺の可能性もない。")
            agreement = None
        if agreement is not None and agreement in targets:
            focus = frozenset({agreement})
            adjustments += (Adjustment(agreement, "agreement", 0,
                f"昼に引き受けた席{agreement}への能力行使を優先。"),)
    if kind is Move.DIVINE and not protocol and agreement is None:
        for target, amount in debate.night_adjustment(view, belief).items():
            priority[target] += amount
            adjustments += (Adjustment(target, "debate", amount,
                f"昼の進行案が成立。席{target}の判定で得られる情報を考慮。"),)
    suspects = Suspects(
        frozenset(i for i in view.alive if belief.probability({i: Role.WOLF}) >= 0.8),
        frozenset(i for i in view.alive if belief.probability({i: Role.FOX}) >= 0.8),
        plan, staging,
    )
    rng = Random(f"{seed}:{view.seat}:{view.day}:{view.round}:{kind.value}")
    results = {t: [] for t in targets}
    viable = [t for t in targets if (not focus or t in focus) and (avoid is None or t != avoid)]
    reply = None
    if planning.get() and kind is Move.VOTE and view.round == 1:
        h = belief.horizon
        reply = Reply.public(view)
        if role in VILLAGE and not (plan or protocol or certain):
            for t in targets:
                row = h.rows[t]
                # Fox wins already carry their own penalty.
                value = row.win - (row.danger - risks[t].fox_win)
                priority[t] += value
                if abs(value) > 1e-8:
                    adjustments += (Adjustment(t, "horizon", value,
                        f"席{t}処刑で村勝ち{row.win:.0%}、村敗北{row.loss:.0%}。"
                        f"夜にさらに人間一人を失うと追加で{row.overnight:.0%}が村敗北。"),)
            # A pledge is not worth an immediate certain loss.
            safe = [t for t in viable if h.rows[t].loss < 1-1e-10]
            if safe and len(safe) < len(viable):
                viable = safe
                focus = frozenset(safe)
        review["horizon"] = dict(slots=h.slots, tight=h.tight,
            rows=[dict(target=t, **asdict(h.rows[t])) for t in targets],
            readers=[i for i, _ in reply.readers])
    deny = replace(reply, deny=True) if reply and reply.readers else None
    execution = None
    if (deliberating.get() and view.day >= 2 and kind in (Move.GUARD, Move.ATTACK)
            and not (protocol or agreement is not None or attack)):
        from .deliberation import tests
        plans = list(tests(view, view.day))
        watched = sorted({i for case in plans for i in case["readers"] if i in view.alive})
        if watched and set(watched).intersection(targets):
            execution = plans[0]["executed"]
            reply = replace(Reply.public(view), watched=tuple(watched), deny=kind is Move.GUARD)
            deny = replace(reply, counter=True)
            review["night_plan"] = dict(watched=watched, executed=execution,
                                       rows=[dict(target=t) for t in targets])
    stress = {t: [] for t in targets}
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
                trial = Forecast(view, roles, scenario_seed, suspects, signals)
                trial.reply = reply
                trial.executed = execution
                results[target].append(trial.play(view, target))
                if deny:
                    alternative = Forecast(view, roles, scenario_seed, suspects, signals)
                    alternative.reply = deny
                    alternative.executed = execution
                    stress[target].append(alternative.play(view, target))
        best = max((results[t] for t in viable), key=lambda runs: runs.count(Preference.WIN))
        if len(best) >= budget or not any(_needs_more(best, results[t]) for t in viable):
            break
        batch = len(best)
    if deny:
        paired = Random(0)
        paired.setstate(rng.getstate())
        original = _rank(results, priority, paired, plan=plan, declared=declared, avoid=avoid,
                         focus=focus, promise=promise)[0][0].target
        summary = review["horizon" if execution is None else "night_plan"]
        summary.update(normal=original, deals=len(results[targets[0]]))
        for row in summary["rows"]:
            t = row["target"]
            row.update(normal=results[t].count(Preference.WIN), denial=stress[t].count(Preference.WIN))
            # Equal stress-test weight; these are paired branches, not extra deals.
            results[t] = _Branches(results[t] + stress[t])
    # Isolate only the direct priority effect. Both rankings see exactly
    # the same discussion, legal set, simulations and random tie-break.
    baseline = None
    if rows:
        paired = Random(0)
        paired.setstate(rng.getstate())
        neutral = {t: value - changes.get(t, 0.) for t, value in priority.items()}
        baseline = _rank(results, neutral, paired, plan=plan, declared=declared, avoid=avoid,
                         focus=focus, promise=promise)[0][0].target
    ranking, criterion = _rank(results, priority, rng, plan=plan if view.round == 1 else None,
                               declared=declared, avoid=avoid, focus=focus, promise=promise)
    if revising.get() and kind is Move.DIVINE and view.day >= 2 and not protocol and agreement is None:
        # Require at least the same simulated outcomes and no sacrifice
        # of fox detection. Information is a separate selection rule.
        prior = ranking[0]
        tests = revision.experiments(view, belief, viable)
        if tests:
            choices = [o for o in ranking if o.target in tests
                       and o.win >= prior.win and o.draw >= prior.draw and o.team >= prior.team
                       and belief.probability({o.target: Role.FOX}) >= belief.probability({prior.target: Role.FOX})]
            best = max(choices, key=lambda o: tests[o.target]["bits"], default=prior)
            if tests.get(best.target, {}).get("bits", 0.) > tests.get(prior.target, {}).get("bits", 0.) + 1e-9:
                ranking = (best, *(o for o in ranking if o != best))
                criterion = "test_story"
            review["experiment"] = dict(original=prior.target, selected=ranking[0].target,
                                         alternatives=list(tests.values()))
    memory = None
    if agreement is not None:
        criterion = "agreement"
    if attack:
        criterion = "counter_raid"
    if protocol:
        criterion = "council"
        adjustments += (Adjustment(ranking[0].target, "council", 0, joint.message()),)
    if agreed:
        criterion = "partner"
    elif counter:
        criterion = "rally"
    if certain:
        criterion = "certain"
    if modern.get() and kind is Move.VOTE:
        memory = remember(view, ranking[0].target, criterion, ranking, avoid, plan)
    return Decision(kind, ranking, len(results[targets[0]]), belief.count, criterion,
                    tuple(sorted(risks.items())), tuple(sorted(trust.items())), plan, belief.intents,
                    belief.lines, board, adjustments, memory, readings, pledged, rows, baseline, review)
