"""Interactive play. Only state() crosses the presentation boundary."""

from dataclasses import asdict, replace
from random import Random

from . import motivation, debate, judgment, revision
from .autoplay import _attack
from ._council import address, council
from ._policy import policy
from ._counterplay import cover_scores
from .adaptation import describe as describe_trends, distribution, observe, trends
from .discovery import opening_search
from .claims import active_claims
from .dialogue import converse, pending, propose_dialogue, requested_target
from .events import Ability, Claim, Phase, Speech, Tactic
from .game import Game
from .rebuttal import propose_rebuttal, replies
from .roles import Role
from .reports import report as research_report
from .positions import ledger
from .version import learning, skeptical, persuading, deliberating, revising, judging, debating, coordinated, integrated, research
from .strategy import Move, _options, decide
from .talk import propose_claim, propose_plan, reaction
from .votes import describe, vote_reasons
from .voices import voice


def _event(item):
    data = {"type": type(item).__name__.lower(), **asdict(item)}
    if isinstance(item, Speech) and item.argument is None:
        data.pop("argument")  # Preserve old public checksums.
    return data


def public_log(events, human):
    """Voice only AI lines. Display wording never changes the clock or the evidence."""
    result = []
    for i, event in enumerate(events):
        item = _event(event)
        if isinstance(event, Speech) and event.actor != human:
            item["text"] = voice(event, events[:i])
        result.append(item)
    return result


def _choices(view):
    """Return public citations available to the human speaker right now."""
    challenges = {r: describe(r, view.events) for r in vote_reasons(view.events)
                  if r.actor != view.seat and r.actor in view.alive}
    return {"challenge": challenges, "rebut": replies(view, view.seat)}


class Session:
    """Human in one seat, or an observer who may switch seats at any time."""

    def __init__(self, variant="A", *, seed=0, human=1, requested=None, samples=2):
        if type(seed) is not int or type(samples) is not int or samples < 1:
            raise ValueError("シードは整数、試行数は正の整数を指定してください。")
        if human is not None and (type(human) is not int or human not in range(1, 10)):
            raise ValueError("参加席は1から9です。")
        self.human = self.pov = human
        self.seed, self.samples = seed, samples
        self._talk_seed = Random(f"talk:{variant}:{seed}").getrandbits(64)
        self.game = Game(variant, seed=seed, seat=human or 1,
                         requested=Role(requested) if requested is not None else None)
        self._done = self._reacted = False
        self._decisions = []
        self._plans = []
        self._predictions = []
        self._forecasts = []
        self._calibration = []
        self._neural = []
        self._probe = None
        self._reviewed_day = None
        self._debate_checked = None
        self._estimates = {}
        self._cases = {}
        self._revisions = set()
        self._opening = False
        self._policy = policy.get()
        self._trends = trends.get()
        self._lines = []
        self._debating = debating.get()
        self._coordinated = coordinated.get()
        self._research = research.get()
        self._snapshot = self._study = None
        self._prepare_night()

    def _need(self):
        g = self.game
        if self.human not in g.alive or g.phase is Phase.ENDED:
            return None, []
        view = g.view(self.human)
        if view.phase is Phase.DAY:
            return None, sorted(view.alive - {self.human})
        options = _options(view, dict(view.known_roles)[self.human])
        if not options or (options[0] is Move.ATTACK and view.day == 1):
            return None, []
        return options[0], [i for i in options[1] if i is not None]

    def state(self):
        """Only seat-visible fields until the game ends, including while dead."""
        g = self.game
        view = g.view(self.pov)
        known, claims = dict(view.known_roles), active_claims(view.events)
        need, targets = self._need()
        choices = _choices(view) if self.human in view.alive and view.phase is Phase.DAY else {}
        outcome = review = None
        if view.outcome is not None:
            outcome = {"side": view.outcome.side, "winners": sorted(view.outcome.winners)}
            review = {"reports": [asdict(r) for r in g.reports], "departed": sorted(g.departed),
                      "decisions": self._decisions, "plans": self._plans}
            if self._calibration:
                from .learning import review as model_review
                review["calibration"] = model_review(view.events, self._calibration)
                from .neural import review as neural_review
                review["neural"] = neural_review(self._neural,view.events,g.roles)
            if self._forecasts:
                review["motives"] = motivation.review(view.events, self._forecasts)
            if self._predictions:
                from .persuasion import review as persuasion_review
                review["persuasion"] = persuasion_review(view.events, self._predictions)
            if self._opening:
                if self._policy:
                    review["endgame"] = {"policy": asdict(self._policy), "lines": list(self._lines)}
                review["search"] = [
                    dict(label=p.label, pairs=p.worst_pairs, cleared=p.guaranteed_clear,
                         responses=len(p.responses)) for p in opening_search()
                ]
            if self._snapshot is not None:
                if self._study is None:
                    self._study = research_report(self._snapshot, self._lines)
                review["research"] = self._study
        state = {
            "variant": view.variant, "day": view.day, "phase": view.phase,
            "round": view.round, "minutes": view.minutes, "human": self.human, "pov": self.pov,
            "alive": sorted(view.alive), "roles": [known.get(i) for i in range(10)],
            "claims": [claims.get(i) for i in range(10)],
            "events": public_log(view.events, self.human), "private": [_event(e) for e in view.private],
            "need": need, "targets": targets, "own_vote": view.own_vote,
            "discussion_done": self._done and view.phase is Phase.DAY,
            "unanswered": [number for number, _ in pending(view)] if choices else [],
            "challenges": list(choices.get("challenge", {}).values()),
            "replies": list(choices.get("rebut", {}).values()), "outcome": outcome, "review": review,
        }

        if self._debating and g.phase is Phase.DAY and self.human in g.alive:
            v = self._ai_view(self.human)
            options = debate.choices(v)
            state["arguments"] = [debate.render(v, a) for a in options]
            if self._probe and self._probe[0] == view.day:
                _, n, t = self._probe
                if not any(e.actor == self.human for e in ledger(view.events, view.day).speeches[n:]):
                    state["clarify"] = t
            if persuading.get():
                from .persuasion import Objection
                state["objections"] = [i for i, a in enumerate(options) if isinstance(a, Objection)]
        if self._coordinated:
            state["commitments"] = ledger(view.events, view.day).summary()
            if review is not None:
                review["commitments"] = [
                    dict(day=day, **ledger(view.events, day).summary())
                    for day in sorted({e.day for e in view.events if isinstance(e, Speech)})
                ]
        if self._opening and self._trends and review is not None:
            report = describe_trends(self._trends)
            report["sample"] = observe(state)
            if self._policy and self._policy.pack and self._trends.adapt_pack:
                report["options"] = distribution(cover_scores(self._policy.pack), self._trends)
            review["adaptation"] = report
        return state

    def act(self, action: dict) -> None:
        """Advance one public step, or commit a human input without auto-speaking."""
        g, actor = self.game, self.human
        kind, target = action.get("type"), action.get("target")
        if kind == "pov":
            if actor is not None and g.phase is not Phase.ENDED:
                raise ValueError("参加中は他の席の視点を見られません。")
            self.pov = g.view(action.get("seat")).seat
            return
        if g.phase is Phase.ENDED:
            raise ValueError("対局は終了しました。")
        need, targets = self._need()
        if kind == "step":
            if need is not None:
                raise ValueError("先に自分の行動を選んでください。")
            if g.phase is Phase.NIGHT:
                self._night(None)
            elif g.phase is Phase.VOTING:
                self._ballot()
            else:
                self._discussion()
            return
        if actor not in g.alive:
            raise ValueError("生存中の参加席だけが行動できます。")
        if kind == "night" and g.phase is Phase.NIGHT:
            if target is None:
                if need not in (None, Move.DEPART, Move.REVIVE):
                    raise ValueError("夜の行動先を選んでください。")
            elif type(target) is not int or target not in targets:
                raise ValueError("この席を夜の行動先には選べません。")
            self._night(target)
        elif kind == "whisper":
            play = action.get("play")
            g.whisper(actor, action.get("text"), fake_seer=action.get("fake_seer"),
                      play=Tactic(play) if play is not None else None)
        elif kind == "vote":
            g.vote(actor, target)
            if g.phase is Phase.VOTING:
                self._ballot()
        elif g.phase is Phase.DAY:
            self._human_speech(action)
            self._done = False
        else:
            raise ValueError("今はその行動を選べません。")

    def _human_speech(self, action):
        g, actor = self.game, self.human
        kind, text = action.get("type"), action.get("text")
        if kind == "end_day":
            g.open_voting()
        elif kind == "claim":
            g.claim(actor, Claim(Role(action.get("role")), action.get("night"), action.get("target"),
                                 action.get("is_wolf"), action.get("retract", False)))
        elif kind == "argue" and self._debating:
            v = self._ai_view(actor)
            options = debate.choices(v)
            index = action.get("index")
            if type(index) is not int or index not in range(len(options)):
                raise ValueError("進行案を選び直してください。")
            a = options[index]
            g._say(actor, debate.render(v, a), argument=a)
        elif kind == "nominate":
            target = action.get("target")
            g.nominate(actor, target, text or f"席{target}を吊りたい。", trust=action.get("trust"))
        elif kind == "speak":
            if not isinstance(text, str) or not text.strip():
                raise ValueError("発言を入力してください。")
            if action.get("trust") is not None:
                g.speak(actor, text, trust=action["trust"])
            else:
                converse(g, actor, text)
        elif kind in ("challenge", "rebut"):
            options = list(_choices(g.view(actor))[kind])
            index = action.get("index")
            if type(index) is not int or index not in range(len(options)):
                raise ValueError("利用できる発言を選んでください。")
            if kind == "challenge":
                g.challenge(actor, options[index])
            else:
                g.rebut(actor, options[index])
        else:
            raise ValueError("不明な行動です。")

    def _ai_view(self, actor):
        view = self.game.view(actor)
        return replace(view, participant=self.human) if self.human is not None else view

    def _argument(self, view, a, text):
        if persuading.get():
            from .persuasion import describe
            if prediction := describe(view, a):
                self._predictions.append(prediction)
        return self.game._say(view.seat, text, argument=a)

    def _discussion(self):
        g = self.game
        if self._done:
            return
        order = sorted(g.alive - {self.human})
        Random(f"speakers:{self._talk_seed}:{g.day}").shuffle(order)
        views = [self._ai_view(i) for i in order]
        for v in views:
            message = propose_dialogue(v, initiate=False)
            if message is not None:
                return converse(g, v.seat, message)
        if deliberating.get() and views and g.minutes >= 60:
            from .deliberation import challenged, answer
            case = challenged(views[0])
            if case and case[1].actor in order:
                speaker = self._ai_view(case[1].actor)
                a = answer(speaker, *case)
                return self._argument(speaker, a, debate.render(speaker, a))
        if (skeptical.get() and views and g.minutes >= 120 and self.human in g.alive
                and (not self._probe or self._probe[0] != g.day)):
            public = g.view()
            book = ledger(public.events, g.day)
            # Reserve at most one clarification turn per day. No peeking at
            # whether the player has already submitted a sealed ballot.
            if (book.speeches and book.speeches[-1].actor == self.human
                    and not book.speeches[-1].argument):
                r = motivation.read(public.events, g.day, self.human)
                if r and r.uncertain and len(book.speeches) in (r.number, r.conflict):
                    speaker = next((i for i in order if i != r.declared), order[0])
                    n = len(book.speeches)+1
                    self._probe = (g.day, n, r.declared)
                    prediction, = motivation.snapshot(public, [r])
                    self._forecasts.append(dict(prediction, question=n, actor=speaker))
                    return g.speak(speaker, r.probe())
        if address(g, order, opening=True, participant=self.human):
            self._opening = True
            return
        if revising.get() and g.minutes >= 60:
            for v in views:
                if (reason := revision.vote_basis(v, v.seat)):
                    from .events import Dialogue, DialogueKind
                    msg = Dialogue(DialogueKind.WITHDRAW)
                    g._say(v.seat, reason + "。その判定に乗った投票宣言は撤回する。", dialogue=msg)
                    return
            if views:
                seen = set()
                for n, e in reversed(debate._turns(views[0])):
                    if e.argument.kind in ("question", "challenge", "defend") or e.actor in seen:
                        continue
                    seen.add(e.actor)
                    if e.actor not in order or (g.day, n) in self._revisions:
                        continue
                    if reason := revision.invalid(views[0], n):
                        self._revisions.add((g.day, n))
                        speaker = self._ai_view(e.actor)
                        prefix = f"#{n}の前提を見直す。{reason}。"
                        alternative = debate.reconsider(speaker, n, e.argument)
                        if alternative:
                            from .persuasion import Address, address_text
                            text = debate.render(speaker, alternative)
                            if isinstance(alternative, Address):
                                text = address_text(speaker, alternative, text)
                            return self._argument(speaker, alternative, prefix + "改めて、" + text)
                        return g.speak(e.actor, prefix + "元の案は保留にする。")
        if not self._reacted and g.minutes >= 120:
            for v in views:
                comment = reaction(v)
                if comment:
                    self._reacted = True
                    return g.speak(v.seat, comment[0], trust=comment[1])
        for v in views:
            claim = propose_claim(v, seed=self._talk_seed)
            if claim is not None:
                return g.claim(v.seat, claim)
        if address(g, order, opening=False, participant=self.human):
            return
        for v in views:
            reply = propose_rebuttal(v)
            if reply is not None:
                return g.rebut(v.seat, reply, recall=True)
        if self._debating and views and not council(views[0]):
            if self._reviewed_day != g.day:
                self._reviewed_day = g.day
                if observation := debate.retrospective(views[0]):
                    return g.speak(views[0].seat, observation)
            # Don't rescore every listener on ordinary chatter once this
            # exchange is finished. Reopen on new claims or human input.
            speeches = ledger(views[0].events, g.day).speeches
            key = (g.day, len([e for e in speeches if e.argument or e.claim or e.actor == self.human]))
            if self._debate_checked != key:
                speakers = views
                if judging.get():
                    last = next((e for e in reversed(speeches) if e.argument), None)
                    if last and judgment.challenge(views[0], last):
                        # Give independent listeners the floor before the two beneficiaries.
                        pair = last.argument.target, last.argument.alternative
                        speakers = sorted(views, key=lambda v: v.seat in pair)
                for v in speakers:
                    a = debate.turn(v)
                    if a:
                        return self._argument(v, a, debate.statement(v, a))
                if any(e.argument for e in speeches):
                    self._debate_checked = key
        for v in views:
            plan = propose_plan(v)
            if plan is None:
                continue
            if self._debating and not plan.reason:
                # Do not immediately follow an argued preference with a conflicting
                # bare nomination. New evidence or a direct challenge may supersede it.
                previous = next((e for e in reversed(v.events) if isinstance(e, Speech)
                                 and e.day == v.day and (e.claim or (e.actor == v.seat and e.argument))), None)
                if (previous and previous.argument and previous.argument.kind not in ("question", "challenge")
                        and previous.argument.target != plan.target and not plan.cites):
                    continue
            if plan.reason:
                g.challenge(v.seat, plan.reason, recall=True)
            else:
                g.nominate(v.seat, plan.target, plan.text, trust=plan.trust, cites=plan.cites)
            self._plans.append({"day": v.day, "actor": v.seat, "target": plan.target,
                                "tactic": plan.tactic, "focus": plan.focus,
                                "text": voice(g.view().events[-1], v.events)})
            return
        for v in views:
            message = propose_dialogue(v, initiate=True, seed=self._talk_seed)
            if message is not None:
                return converse(g, v.seat, message)
        self._done = True
        if self.human not in g.alive:
            g.open_voting()

    def _choice(self, view):
        key = f"move:{view.variant}:{self.seed}:{view.day}:{view.phase}:{view.round}:{view.seat}"
        return decide(view, seed=Random(key).getrandbits(64), samples=self.samples)

    def _prepare_night(self):
        """A human wolf hears the partner's suggestion before committing the pack's order."""
        g = self.game
        self._partner = {}
        if self.human not in g.alive or g.roles[self.human] is not Role.WOLF:
            return
        for actor, role in g.view(self.human).known_roles:
            if actor == self.human or actor not in g.alive or role is not Role.WOLF:
                continue
            choice = self._choice(g.view(actor))
            self._partner[actor] = choice
            line = ("今夜は席0を襲うよ。明日の騙りや動きを相談しよう。" if g.day == 1
                    else f"今夜は席{choice.target}を噛みたい。最後は任せるよ。")
            g.whisper(actor, line)

    def _orders(self):
        """Collect votes or orders from independent seat views before any commit."""
        g = self.game
        if self._research and g.phase is Phase.VOTING and g.round == 1:
            # Preserve a midgame ballot before the result or private cards exist in the view.
            if self._snapshot is None or abs(len(g.alive)-6) <= abs(len(self._snapshot.alive)-6):
                self._snapshot = g.view()
        if self._opening and self._policy and g.phase is Phase.VOTING and g.round == 1:
            plan = council(replace(g.view(), participant=self.human))
            if plan:
                self._lines.append(dict(day=g.day, **asdict(plan)))
        orders = {move: {} for move in Move}
        attacks = {}
        memories = {}
        for actor in sorted(g.alive - {self.human}):
            v = self._ai_view(actor)
            choice = self._partner.get(actor) or self._choice(v)
            if choice is None:
                continue
            target = choice.target
            if choice.kind is Move.ATTACK:
                attacks[actor] = choice
            elif not integrated.get() and choice.kind in (Move.DIVINE, Move.GUARD, Move.REVIVE):
                agreed = requested_target(v, Ability(choice.kind.value))
                if (choice.criterion != "council" and agreed is not None
                        and any(o.target == agreed for o in choice.ranking)):
                    target = agreed
            orders[choice.kind][actor] = target
            if choice.memory:
                memories[actor] = choice.memory
            revision_log = {}
            if choice.review:
                revision_log = dict(choice.review)
                snapshot = revision_log.pop("snapshot", None)
                if snapshot:
                    if actor in self._estimates:
                        revision_log["change"] = revision.compare(v, self._estimates[actor], snapshot)
                    if deliberating.get():
                        for row in revision_log["hypotheses"]:
                            row["before"] = self._cases.get((actor, row["day"], row["number"]))
                        for row in snapshot["cases"]:
                            self._cases[actor, snapshot["day"], row["number"]] = row["before"]
                    self._estimates[actor] = snapshot
            self._decisions.append({
                **({"revision": revision_log} if revision_log else {}),
                "day": v.day, "round": v.round, "actor": actor, "kind": choice.kind,
                "target": target, "preferred": choice.target, "samples": choice.samples,
                **({"memory": asdict(choice.memory)} if choice.memory else {}),
                **({"judgments": [asdict(row) for row in choice.judgments],
                    "without_argument_weight": choice.without_argument_weight} if choice.judgments else {}),
                **({"social": {"pledged": choice.pledged,
                               "others": [r.summary() for r in choice.readings]}}
                   if choice.readings else {}),
                "criterion": choice.criterion, "ranking": [asdict(o) for o in choice.ranking],
                "perspective": choice.perspective.summary(actor) if choice.perspective else None,
                "adjustments": [asdict(a) for a in choice.adjustments if a.target == target],
            })
        return orders, attacks, memories

    def _night(self, target):
        g = self.game
        orders, attacks, _ = self._orders()
        need, _ = self._need()
        if need is not None:
            orders[need][self.human] = target
        if self.human in g.alive and g.roles[self.human] is Role.WOLF:
            attack = 0 if g.day == 1 else target
        else:
            attack = _attack(g, attacks, self._talk_seed, True)
        g.resolve_night(attack=attack, divinations=orders[Move.DIVINE], guards=orders[Move.GUARD],
                        revive=next(iter(orders[Move.REVIVE].values()), None),
                        depart=any(t is not None for t in orders[Move.DEPART].values()))
        self._done = self._reacted = False
        self._partner.clear()

    def _ballot(self):
        if learning.get() and self.game.round == 1:
            from .learning import snapshot
            from .neural import observe
            from .perspective import perspective
            public = replace(self.game.view(), participant=self.human)
            self._calibration.extend(snapshot(public))
            board = perspective(public)
            self._neural.append(observe(public,board,board.public_wolf,self.human))
        if skeptical.get() and self.game.round == 1:
            self._forecasts.extend(motivation.at_ballot(self.game.view()))
        orders, _, memories = self._orders()
        for actor, target in orders[Move.VOTE].items():
            self.game.vote(actor, target, memory=memories.get(actor))
        if self.game.phase is Phase.NIGHT:
            self._prepare_night()
