"""Choose one public role claim or report from a single seat's observations."""

from collections import Counter
from dataclasses import replace
from random import Random

from ._diversion import diversion
from ._plan import Plan, Tactic
from ._tactics import MIN_CREDIBILITY, fox_plan
from ._wolf import partner_plan, partner_reading
from .claims import Claim, NAMES, records
from .events import (
    Ability, Action, Ballot, Dawn, DialogueKind, Phase, ReasonKind, RebuttalKind, Speech, View, VoteReason, Whisper,
)
from .inference import Belief, Contradiction, infer
from .intents import IntentKind, describe_intent
from .memory import preface, recall, statements
from .rebuttal import can_endorse, speeches
from .roles import Role
from .version import coordinated, advanced, integrated, modern
from ._rally import accepted_request, rally
from ._counterplay import counter_cover
from ._council import active, council
from .discovery import TOWN
from .ballot import VILLAGE, comparison, declarations, guide, shortlist
from .votes import describe, pivotal, vote_reasons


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
        if view.seat == actor:
            return Role.SEER
        if advanced.get() and threatened and view.variant != "B":
            # A public black, or two independent nominations, can justify
            # giving up concealment. Do not mechanically counter every attack.
            capacity = 2 if view.variant == "F" else 1
            rivals = sum(i in view.alive and cs[-1].role is Role.HUNTER
                         for i, cs in records(view.events).items())
            chance = .70 if view.day >= 3 or rivals >= capacity else .40
            if Random(f"diary:{seed}:{view.seat}:{view.day}").random() < chance:
                return Role.HUNTER
        return None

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
                if role is Role.HUNTER and night >= 2:
                    return night, sorted(alive - {view.seat} - set(event.missing))
                if executed is not None and role is Role.MEDIUM:
                    return night, [executed]
            alive.difference_update(event.missing)
            if event.revived is not None:
                alive.add(event.revived)
            executed = None
    return None, []


def _bluff(view, role, history, seed):
    """Test the cover against public facts, with no actual private orders."""
    if role not in (Role.SEER, Role.MEDIUM) and not (advanced.get() and role is Role.HUNTER):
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
            infer(replace(cover, private=orders + extra), use_claims=False, use_votes=False)
            return True
        except Contradiction:
            return False

    if not plausible():
        return Claim(role, retract=True) if history else None
    if night is None:
        return Claim(role)

    rng = Random(f"report:{seed}:{view.seat}:{night}")
    if role is Role.HUNTER:
        # Only cite targets available on that night. Rank them using the
        # public ledger as it stood at dusk, never a wolf's actual orders.
        prefix = view.events[:next(i for i, e in enumerate(view.events)
                                   if isinstance(e, Dawn) and e.day == night + 1)]
        claims = records(prefix)
        agreed = None
        today = speeches(prefix, night)
        for e in today:
            msg = e.dialogue
            if (e.actor == view.seat and msg and msg.kind is DialogueKind.AGREE
                    and today[msg.reply_to-1].dialogue.kind is DialogueKind.GUARD):
                agreed = msg.target
        rng.shuffle(targets)
        def value(i):
            card = claims[i][-1].role if i in claims else None
            return i == agreed, card is Role.SEER, card in (Role.MEDIUM, Role.MAGICIAN)
        for target in sorted(targets, key=value, reverse=True):
            if plausible((Action(night, ability, target),)):
                return Claim(role, night, target)
        return Claim(role, retract=True) if history else None

    allies = {i for i, card in view.known_roles if card is Role.WOLF}
    tested = {c.target for c in history}
    pledge = None
    if role is Role.SEER and view.seat in allies:
        if advanced.get() and view.participant in allies:
            call = declarations(view).get(view.seat)
            if call and accepted_request(view, call.nomination):
                pledge = call.nomination
        if pledge is None and allies.intersection(targets) - tested:
            plan = partner_reading(view, rng)
            if plan and plausible((Action(night, ability, *plan),)):
                return Claim(role, night, *plan)
        # Never reverse a planned verdict just to force a report on the partner.
        targets = [i for i in targets if i not in allies]
    if advanced.get() and dict(view.known_roles)[view.seat] is Role.MADMAN:
        # A madman can estimate allies but never sees the real pack.
        belief = infer(view)
        likely_allies = {i for i in targets if belief.probability({i: Role.WOLF}) >= .40}
    else:
        likely_allies = set()
    rng.shuffle(targets)
    # Prefer a fresh, living target. Sometimes give a known ally a white result.
    defend = rng.random() < 0.35
    targets.sort(key=lambda i: (i in tested, i not in view.alive, defend and i not in allies))
    for target in targets:
        black = target not in allies and target not in likely_allies and rng.random() < (0.25 if night == 1 else 0.45)
        for result in (black, not black):
            # A player may have asked for a vote before this morning's CO.
            # Do not immediately contradict the promise with our own story.
            if pledge is not None and result != (target == pledge):
                continue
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
    if coordinated.get():
        nominations = {(i, e.nomination) for i, e in declarations(view).items()}
    pressure.update(i for i, n in Counter(i for _, i in nominations).items() if n >= 2)

    if seat == 0 and active(view):
        return None
    disclose = active(view) and view.day == 2 and not history
    if disclose and role in (Role.VILLAGER, Role.HUNTER, Role.MEDIUM):
        return Claim(role)
    if role is Role.WOLF or role in _BLUFF_RATE:
        cover = history[-1].role if history else _cover(
            view, role, seed, seat in pressure, others[Role.SEER],
        )
        if disclose and role is Role.WOLF:
            cover = counter_cover(view, seed) or cover
        if disclose and not cover:
            # Keep an agreed seer bluff, otherwise choose a cover independently.
            cover = Random(f"cover-pool:{seed}:{seat}").choice(
                [r for r in TOWN if r is not Role.SEER])
        claim = _bluff(view, cover, history, seed) if cover else None
        return Claim(cover) if disclose and not claim else claim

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


def _argument(
    view: View, belief: Belief, targets: frozenset[int], pressure: Counter,
    previous: int | None,
) -> VoteReason | None:
    """If two public cases are close, continue an existing line of inquiry."""
    cited = {e.reason.actor for e in view.events if isinstance(e, Speech)
             and e.day == view.day and e.reason is not None}
    if len(cited) >= 2:
        return None
    candidates = {}
    for reason in belief.vote_reasons:
        actor = reason.actor
        if (reason.day != view.day - 1 or actor not in targets
                or actor in cited or pressure[actor] >= 2):
            continue
        hostile = belief.hostility(actor)
        verdict = reason.kind in (ReasonKind.BLACK_DODGE, ReasonKind.WHITE_VOTE)
        if hostile < (0.30 if verdict else 0.45):
            continue
        candidates[reason] = (verdict, pivotal(reason, view.events),
                              hostile + 0.05 * (actor == previous))
    return max(candidates, key=candidates.get, default=None)


def _follow_up(view, belief, targets, pressure, previous):
    """Check for a continuing suspicion or a report that lost our support."""
    if view.day < 3 or not any(isinstance(e, Speech) and e.actor == view.seat
                               and (e.trust is not None or e.nomination is not None)
                               for e in view.events):
        return None
    history = recall(view)
    if not history.outlooks:
        return None
    last = history.outlooks[-1]
    prior, current = dict(last.credibility), belief.credibility()
    for day, witness in reversed(history.endorsements):
        if (day == last.day and witness in targets and pressure[witness] < 2
                and prior.get(witness, 0) >= MIN_CREDIBILITY and current.get(witness, 1) < 0.10
                and belief.hostility(witness) >= 0.50):
            return Plan(witness, f"席{witness}の報告は今の状況だと信じにくい。騙りを疑ってる。")
    if (previous in targets and pressure[previous] < 2 and history.proposals[-1][0] == last.day
            and dict(last.suspicion).get(previous, 0) >= 0.45 and belief.hostility(previous) >= 0.50
            and belief.hostility(previous) + 0.05 >= max(map(belief.hostility, targets))):
        return Plan(previous, f"開票後も席{previous}への疑いが残ってる。今日もここを推したい。")
    return None


def _question_motive(view, belief, targets, pressure, previous):
    cited = {e.cites for e in view.events if isinstance(e, Speech) and e.cites}
    if any(isinstance(e, Speech) and e.day == view.day and e.cites for e in view.events):
        return None
    choices = {}
    for read in belief.intents:
        if (read.actor not in targets or read.day < view.day - 1 or read.citation in cited
                or pressure[read.actor] >= 2):
            continue
        chance = belief.hostility(read.actor)
        sacrifice = read.kind is IntentKind.BUS
        if chance >= (0.25 if sacrifice else 0.40):
            choices[read] = (sacrifice, read.points, chance + 0.05 * (read.actor == previous))
    # A relationship needs both a plausible pair and a living suspect.
    # Avoid doubling up with the same proposal's individual motive.
    cases = {}
    for line in belief.lines:
        if (line.points <= 0 or line.actor not in targets or line.citation in cited
                or pressure[line.actor] >= 2 or line.citation[0] < view.day - 2):
            continue
        pair = belief.probability({i: Role.WOLF for i in line.pair})
        wolf = belief.probability({line.actor: Role.WOLF})
        if pair >= 0.04 and wolf >= 0.18:
            cases[line] = pair + 0.05 * (line.actor == previous)
    if cases and not any(r.kind is IntentKind.BUS for r in choices):
        line = max(cases, key=cases.get)
        return Plan(line.actor, line.reason + f"私は席{line.actor}を疑うよ。", line=line)
    if choices:
        read = max(choices, key=choices.get)
        return Plan(read.actor, describe_intent(read), read=read)
    return None


def _choose(view, nominations, previous):
    seat = view.seat
    known = dict(view.known_roles)
    role = known[seat]
    allies = {i for i, r in known.items() if r is Role.WOLF}
    targets = view.alive - {seat} - allies
    pressure = Counter(nominations.values())
    if (0 in targets and view.variant != "B" and role not in (Role.FOX, Role.BAT)
            and pressure[0] < 2 and any(isinstance(e, Dawn) and e.day == 2 and 0 not in e.missing
                                        for e in view.events)):
        return Plan(0, "初夜の襲撃先は席0固定。生きていた席0が狐だよ。先に吊ろう。")
    active = records(view.events)
    ledger = {i: claims for i, claims in active.items() if i != seat}
    reads = {c.target: c.is_wolf for c in active.get(seat, ()) if c.is_wolf is not None}
    reports = [(actor, c) for actor, history in ledger.items()
               for c in history if c.is_wolf is not None]
    eligible = frozenset(i for i in targets if reads.get(i) is not False)
    village = role not in (Role.WOLF, Role.MADMAN, Role.SPY, Role.FOX, Role.BAT)
    belief = None
    if role is Role.SLAVE:
        noble = next(i for i, r in known.items() if r is Role.NOBLE)
        # Seek a vote while the village still has time for a missed execution.
        # Never cite the private identity or pretend to have investigated it.
        if noble in eligible and len(view.alive) >= 7 and pressure[noble] < 2:
            if pressure[noble]:
                return Plan(noble, f"私も席{noble}が気になる。今日はここに入れたい。")
            if previous != noble:
                return Plan(noble, f"まだ迷ってるけど、吊るなら席{noble}かな。みんなはどう見てる？")
    if village and view.day >= 3 and view.variant != "B":
        belief = infer(view)
        plan = fox_plan(belief, voter=seat)
        if plan:
            if pressure[plan.target] >= 2:
                return None
            return Plan(plan.target,
                        f"席{plan.hold}が最後の狼かも。今日は残して、狐候補の席{plan.target}を吊りたい。")

    if advanced.get() and role is Role.WOLF and (counter := rally(view)):
        if infer(view).execution_risks()[counter.target].fox_win < .30:
            return counter.statement(view)
    wolf_plan = partner_plan(view, eligible) if role is Role.WOLF else None
    if wolf_plan and wolf_plan.tactic is Tactic.BUS:
        return wolf_plan
    # Honor a live result already on record, including a deliberate bluff.
    for target, black in reads.items():
        if black and target in targets:
            return Plan(target, f"私の●の席{target}を吊りたい。")
    if role in (Role.MADMAN, Role.SPY, Role.FOX) and (reports or nominations or view.day >= 3):
        belief = belief or infer(view)
        redirect = diversion(view, belief, eligible)
        if redirect:
            return redirect
    for actor, claim in reports:
        if actor in eligible and claim.target == seat and claim.is_wolf:
            return Plan(actor, f"私に●を出した席{actor}は偽だよ。今日はここを吊りたい。")
    if wolf_plan:
        return wolf_plan
    for actor, claim in reports:
        if actor in eligible and reads.get(claim.target) is not None and (
            reads[claim.target] != claim.is_wolf
        ):
            return Plan(actor, f"席{claim.target}の判定が私と逆だね。席{actor}に投票したい。")

    question = None
    if village and (nominations or view.day >= 3):
        belief = belief or infer(view)
        question = _question_motive(view, belief, eligible, pressure, previous)
        if question and (question.line or question.read.kind is IntentKind.BUS):
            return question
    if view.day >= 3 and any(r.day == view.day - 1 for r in vote_reasons(view.events)):
        belief = belief or infer(view)
        candidates = eligible
        if role is Role.MADMAN:
            candidates = frozenset(i for i in eligible if belief.probability({i: Role.WOLF}) < 0.4)
        reason = _argument(view, belief, candidates, pressure, previous)
        if reason is not None:
            return Plan(reason.actor, describe(reason, view.events), reason=reason)

    if role in (Role.WOLF, Role.MADMAN, Role.SPY):
        return None
    if not reports and previous is None:
        return question
    belief = belief or infer(view)
    trust = belief.credibility()
    candidates = [(actor, c.target) for actor, c in reports if c.is_wolf and c.target in eligible
                  and c.target not in reads and pressure[c.target] < 2 and trust[actor] >= MIN_CREDIBILITY
                  and can_endorse(view.variant, active, seat, actor)]
    if candidates:
        chances = {i: belief.probability({i: Role.WOLF}) for _, i in candidates}
        strong = [i for i in chances if chances[i] > 0.45]
        if strong:
            target = max(strong, key=lambda i: chances[i] + 0.05 * (i == previous))
            speaker = max((actor for actor, i in candidates if i == target), key=trust.get)
            return Plan(target, f"席{speaker}の判定を信じる。●の席{target}に投票したい。", trust=speaker)
    rivals = [i for i, claims in ledger.items() if claims[-1].role is Role.SEER
              and i in eligible and pressure[i] < 2 and trust[i] < 0.1]
    if rivals:
        wolf = max(rivals, key=lambda i: belief.probability({i: Role.WOLF}))
        if belief.probability({wolf: Role.WOLF}) > 0.45:
            return Plan(wolf, f"席{wolf}の占い結果は信じにくい。狼の騙りを疑っているよ。")
    if village:
        return question or _follow_up(view, belief, eligible, pressure, previous)
    return None


def propose_plan(view: View) -> Plan | None:
    """Make one private decision and render only its public justification."""
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    if view.phase is not Phase.DAY or view.seat not in view.alive:
        return None
    nominations = {i: e.nomination for i, e in declarations(view).items()}
    if view.seat in nominations:
        if advanced.get() and (counter := rally(view)) and counter.target != nominations[view.seat]:
            # No loops, no silent change after a pledge. A new outsider's
            # nomination must have appeared since this seat's first suggestion.
            calls = [e for e in speeches(view.events, view.day) if e.nomination is not None]
            own = [e for e in calls if e.actor == view.seat]
            if (len(own) == 1 and counter.threatened == view.seat
                    and calls[-1].nomination in (counter.threatened, counter.target)
                    and calls[-1].actor != view.seat and view.minutes >= 60
                    and infer(view).execution_risks()[counter.target].fox_win < .30):
                return counter.statement(view, nominations[view.seat])
        return None
    previous = next((e.nomination for e in reversed(statements(view)) if e.nomination is not None), None)
    if joint := council(view):
        role = dict(view.known_roles)[view.seat]
        pack = {i for i, card in view.known_roles if card is Role.WOLF}
        # A cover can support a popular motion too. Never turn one particular
        # phrase into a reliable test for the speaker's allegiance.
        if joint.target != view.seat and (role in TOWN or (
                role is not Role.FOX and joint.target not in pack and view.seat % 2 == view.day % 2)):
            if joint.target == 0:
                return Plan(0, ("狐を先に落とそう。席0に投票するよ。",
                                "この人数なら、席0を残すのは危ないよ。",
                                "狼を吊り切る前に席0に入れたい。")[view.seat % 3])
            group = records(view.events)[joint.target][-1].role
            target = joint.target
            return Plan(target, (f"{NAMES[group]}COの内訳から、席{target}に入れたい。",
                                 f"席{target}の{NAMES[group]}CO、ほかの申告と比べると怪しいよ。",
                                 f"私も席{target}を候補にする。本人の説明を聞きたい。",
                                 f"票をまとめるなら席{target}がいいと思う。")[view.seat % 4])
    plan = _choose(view, nominations, previous)
    if modern.get() and plan is None and len(view.alive) == 3:
        target = shortlist(view, infer(view))
        if target is not None:
            other = next(iter(view.alive - {view.seat, target}))
            history = comparison(view, target) + comparison(view, other)
            lines = (
                f"席{other}より席{target}を疑ってる。席{target}の意見を聞きたい。",
                f"席{target}、あの票の理由を聞かせて。今は席{other}より気になってる。",
                f"二人の票を比べると、私は席{target}に入れたい。席{other}はどう思う？",
                f"まだ決めきれないけど、今の候補は席{target}だよ。席{other}の見方も聞きたい。",
            )
            index = (view.seat + view.day + target) % len(lines) if advanced.get() else 0
            plan = Plan(target, history + lines[index])
    if plan is None:
        return None
    if (integrated.get() and dict(view.known_roles)[view.seat] in VILLAGE
            and not plan.reason and not plan.cites):
        if not guide(view, infer(view)).accepts(plan.target):
            # Retain questions and challenges, but do not pledge against a
            # known constraint. Never fill the gap with an undisclosed card.
            return None
    lead = preface(view, plan.target, plan.trust)
    return replace(plan, previous=previous, text=lead + plan.text)


def propose_statement(view: View) -> VoteReason | tuple[int, str] | None:
    """Compatibility interface preserving the original ballot citation."""
    plan = propose_plan(view)
    if plan is not None:
        return plan.reason or (plan.target, plan.text)
    return None


def propose_nomination(view: View) -> tuple[int, str] | None:
    """Return just the public target and text, with no strategic information."""
    plan = propose_plan(view)
    return (plan.target, plan.text) if plan else None


def reaction(view: View) -> tuple[str, int | None] | None:
    """Voice a material change of mind immediately after another seat's reply."""
    if not isinstance(view, View) or view.seat is None:
        raise ValueError("a seat-specific View is required")
    if view.phase is not Phase.DAY or view.seat not in view.alive or not view.events:
        return None
    event = view.events[-1]
    if not isinstance(event, Speech) or not event.rebuttal:
        return None
    reply = event.rebuttal
    question = speeches(view.events, event.day)[reply.reply_to - 1]
    if (view.seat in (question.actor, event.actor, reply.source)
            or (question.reason and view.seat in (question.reason.target, question.reason.other))
            or reply.kind in (RebuttalKind.CHANGE, RebuttalKind.BREAK_TIE)):
        return None
    after = infer(view)
    assessment = next((a for a in after.assessments if a.actor == event.actor
                       and a.day == event.day and a.reply == reply), None)
    if not assessment or not assessment.points:
        return None
    before = infer(replace(view, events=view.events[:-1], minutes=view.minutes + event.minutes))
    actor = event.actor
    if reply.kind in (RebuttalKind.WHITE_REPORT, RebuttalKind.MEDIUM_REPORT):
        roles = (Role.WOLF,)
        subject = f"席{actor}が狼という見方"
    else:
        roles = (Role.WOLF, Role.SPY, Role.MADMAN, Role.FOX)
        subject = f"席{actor}への疑い"
    left, right = before.distribution(actor), after.distribution(actor)
    shift = sum(right[r] - left[r] for r in roles)
    if abs(shift) < 0.025 or shift * assessment.points <= 0:
        return None
    ledger = records(view.events)
    for c in ledger.get(view.seat, ()):
        if c.target == actor and c.is_wolf is not None and c.is_wolf != (shift > 0):
            return None
    if reply.kind is RebuttalKind.CONTESTED:
        detail = (f"席{reply.source}の騙りを疑うのは分かる。" if shift < 0 else
                  f"席{reply.source}の報告を私は信用してる。そこを吊りに行ったのは気になるね。")
        if shift > 0 and not can_endorse(view.variant, ledger, view.seat, reply.source):
            return None
    elif reply.kind is RebuttalKind.OPENING_FOX:
        detail = "初夜を生き延びた席0を先に吊るのは納得だよ。"
    elif reply.source is not None:
        if shift < 0 and not can_endorse(view.variant, ledger, view.seat, reply.source):
            return None
        detail = (f"席{reply.source}の報告は私も信用してる。" if shift < 0 else
                  f"その説明は席{reply.source}の報告頼みだね。私はそこを信用できない。")
    elif reply.kind is RebuttalKind.LAST_WOLF:
        detail = ("あの時点なら狐を警戒するのも分かる。" if shift < 0 else
                  "あそこで最後の狼を吊って狐が勝つ展開は考えにくいな。")
    elif reply.kind is RebuttalKind.NON_WOLF:
        target = question.reason.target
        detail = (f"席{target}が狼の味方という読みは分かる。" if shift < 0 else
                  f"席{target}が狼の味方というのは、私には考えにくいな。")
    else:
        detail = f"確かに第{reply.round}回の票はその説明と合うね。"
    endorses = shift > 0 if reply.kind is RebuttalKind.CONTESTED else shift < 0
    text = detail + (subject + "は少し弱まったよ。" if shift < 0 else subject + "が強まったよ。")
    return text, reply.source if endorses else None


def propose_reaction(view: View) -> str | None:
    """Convenience interface returning only the listener's words."""
    result = reaction(view)
    return result[0] if result else None
