"""Bounded deliberation over today's execution and tomorrow's evidence.

Public premises are reconstructed from the prefix. Private estimates select a
position but never supply facts to the renderer or the human's menu.
"""
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from math import log2

from . import judgment, deliberation, persuasion
from .version import skeptical, judging, planning, deliberating, persuading
from .claims import NAMES, records
from .events import Argument, Ballot, Speech
from .inference import infer
from .positions import ledger
from .roles import Role as R


def entropy(p):
    return -p*log2(p) - (1-p)*log2(1-p) if 0 < p < 1 else 0.


@dataclass(frozen=True)
class Route:
    target: int
    probe: int | None
    witness: int | None
    removal: float
    loss: float
    reading: float
    scan: float
    fox_risk: float
    margin: float = 0.
    danger: float = 0.
    wolf: float = 0.

    @property
    def value(self):
        # Relative priorities, never advertised as win estimates.
        return self.removal - self.loss + .22*self.reading + .14*self.scan - self.fox_risk + self.margin


def routes(view, belief):
    """Compare legal removals on a shared posterior. Information is conditional
    on a true claimant surviving and reporting honestly.
    """
    stories = records(view.events)
    living = sorted(view.alive)
    trust = belief.credibility()
    risks = belief.execution_risks()
    role = {i: cs[-1].role for i, cs in stories.items() if i in view.alive}
    def weight(i):
        if i == view.seat:
            return float(dict(view.known_roles).get(i) == role[i])
        return trust.get(i, 0.)
    probes = []
    for i in living:
        if role.get(i) is not R.SEER:
            continue
        seen = {c.target for c in stories[i]}
        p = belief.probability({i: R.SEER})
        if not p:
            continue
        for t in living:
            if t != i and t not in seen:
                uncertainty = entropy(belief.probability({i: R.SEER, t: R.WOLF})/p)
                probes.append((weight(i)*uncertainty, t, i))
    result = {}
    for t in living:
        d = belief.distribution(t)
        # Each medium hypothesis is exclusive in the supported rosters.
        reading = 0.
        for i in (() if planning.get() else living):
            if i == t or role.get(i) is not R.MEDIUM:
                continue
            p = belief.probability({i: R.MEDIUM})
            if p:
                reading += weight(i)*entropy(belief.probability({i: R.MEDIUM, t: R.WOLF})/p)
        scan, probe, witness = max((x for x in probes if t not in x[1:]), default=(0., None, None))
        margin = danger = 0.
        if planning.get():
            h = belief.horizon
            cost = h.rows[t]
            danger = cost.danger
            margin = cost.win - danger + risks[t].fox_win
            readers = [i for i in living if i != t and role.get(i) is R.MEDIUM]
            reading = sum(h.information(t, i, R.MEDIUM, t) for i in readers)
            if len(readers) == 1:
                reading = (reading + h.information(t, readers[0], R.MEDIUM, t, raid=True))/2
            if witness is not None:
                scan = (h.information(t, witness, R.SEER, probe) +
                        h.information(t, witness, R.SEER, probe, raid=True))/2
        loss = sum(d[r] for r in (R.SEER, R.MEDIUM, R.HUNTER, R.MAGICIAN))
        removal = d[R.WOLF] + .65*d[R.FOX] + .35*(d[R.MADMAN]+d[R.SPY])
        result[t] = Route(t, probe if scan else None, witness if scan else None,
                          removal, .42*loss, reading, scan, risks[t].fox_win, margin, danger, d[R.WOLF])
    return result


def public(view):
    return replace(view, seat=None, private=(), known_roles=(), vote_memory=(), own_vote=None,
                   participant=None, requested_silence=False)


@lru_cache(maxsize=8)
def public_margin(view):
    h = infer(view).horizon
    return h.tight, tuple(sorted(h.slots))


def _board(view):
    return _public_routes(view, planning.get())


@lru_cache(maxsize=12)
def _public_routes(view, mode):
    return routes(view, infer(view))


def _reports(stories, target):
    return [(i, c.is_wolf) for i, cs in stories.items() for c in cs
            if c.role is R.SEER and c.target == target and c.is_wolf is not None]


def issue(view):
    """Salience and disagreement select a question, independently of its answer."""
    stories = records(view.events)
    book = ledger(view.events, view.day)
    calls = book.positions()
    counts = Counter(e.nomination for e in calls.values())
    last = next((dict(e.votes) for e in reversed(view.events) if isinstance(e, Ballot)), {})
    votes = Counter(last.values())
    if len(view.alive) < 3 or not (stories or counts or votes):
        return None
    board = _board(public(view))
    groups = Counter(cs[-1].role for i, cs in stories.items() if i in view.alive)
    def salience(t):
        reports = _reports(stories, t)
        witnesses = len({i for i, _ in reports})
        disagreement = len({sign for _, sign in reports}) > 1
        rival = t in stories and groups[stories[t][-1].role] > 1
        return (witnesses + 1.5*disagreement + .7*rival + counts[t] + .25*votes[t]
                + board[t].value)
    if deliberating.get() and view.participant not in dict(book.votes):
        if conflict := deliberation.dispute(view):
            return conflict
    ranked = sorted(board, key=salience, reverse=True)
    human = dict(book.votes).get(view.participant)
    first = book.speeches[human-1].nomination if human else ranked[0]
    second = max((t for t in ranked if t != first),
                 key=lambda t: salience(t) + abs(board[first].loss-board[t].loss))
    return first, second


def _turns(view):
    return [(n, e) for n, e in enumerate(ledger(view.events, view.day).speeches, 1) if e.argument]


def changed_topic(view, turns):
    if not turns or view.participant is None:
        return False
    n, last = turns[-1]
    book = ledger(view.events, view.day)
    vote = dict(book.votes).get(view.participant)
    return bool(vote and vote > n and book.speeches[vote-1].nomination not in (
        last.argument.target, last.argument.alternative))


def choices(view):
    """All public arguments a human can make now, with a stable same-day link."""
    turns = _turns(view)
    answers = []
    if deliberating.get() and (case := deliberation.challenged(view)) and case[1].actor == view.seat:
        ref, e = case
        a = e.argument
        if persuading.get():
            objection = persuasion.addressed_objection(view, ref)[2]
            backup = persuasion.argument_case(view, ref, a, objection)[0]
        else:
            backup = deliberation.backup(view, ref, a)
        if backup:
            answers.append(Argument("defend", a.target, a.alternative, reply_to=ref))
        answers.append(Argument("concede", a.target, a.alternative, reply_to=ref))
    if len(turns) >= 5:
        return answers
    if turns and not changed_topic(view, turns):
        n, previous = turns[-1]
        pair = (previous.argument.target, previous.argument.alternative)
    else:
        n, pair = None, issue(view)
    if not pair:
        return []
    board = _board(public(view))
    options = [a for t, other in (pair, pair[::-1]) if t != view.seat
               for a in reasons(view, t, other, board, n)]
    if (judging.get() and n and view.seat == view.participant and previous.actor != view.seat
            and judgment.challenge(view, previous)):
        options.append(Argument("challenge", *pair, reply_to=n))
    if persuading.get() and n and view.seat == view.participant and previous.actor != view.seat:
        options.extend(persuasion.objections(view, n, previous))
    return options + answers


def reasons(view, t, other, board, ref):
    stories = records(view.events)
    keep = stories.get(other, ())
    reports = _reports(stories, t)
    if board[t].reading > 0 and reports:
        yield Argument("verify", t, other, reply_to=ref)
    if keep and keep[-1].role in (R.SEER, R.MEDIUM, R.HUNTER, R.MAGICIAN):
        yield Argument("preserve", t, other, reply_to=ref)
    if board[t].probe is not None:
        yield Argument("inspect", t, other, board[t].probe, ref, board[t].witness)
    if board[other].fox_risk > board[t].fox_risk:
        yield Argument("delay", t, other, reply_to=ref)
    yield Argument("pressure", t, other, reply_to=ref)
    if planning.get() and board[other].danger - board[t].danger > .05:
        yield Argument("survive", t, other, reply_to=ref)


def render(view, a):
    if isinstance(a, persuasion.Objection):
        return persuasion.question(view, a)
    if persuading.get() and a.kind in ("defend", "concede"):
        return persuasion.response(view, a)
    if a.kind in ("concede", "defend"):
        return deliberation.response_text(view, a)
    if a.kind == "challenge":
        last = _turns(view)[-1][1]
        text = judgment.challenge(view, last)
        if skeptical.get():
            from .motivation import read
            stance = read(view.events, view.day, last.actor)
            if stance and stance.conflict == a.reply_to:
                text = f"席{last.actor}、#{stance.number}の席{stance.declared}への投票宣言と順番が違うね。" + text
        return text
    t, other = a.target, a.alternative
    stories = records(view.events)
    reports = _reports(stories, other if a.kind == "question" else t)
    fact = "、".join(f"席{i}が{'●' if sign else '○'}" for i, sign in reports[:3])
    if a.kind == "verify":
        branches = []
        for sign in (True, False):
            rivals = [i for i, black in reports if black != sign]
            if rivals:
                branches.append(f"{'●' if sign else '○'}なら席{rivals[0]}の占いと矛盾")
        return f"席{other}を残し、席{t}を吊って霊能と照合したい。霊能が" + "、".join(branches) + "するよ。"
    if a.kind == "preserve":
        name = NAMES[stories[other][-1].role]
        return f"席{other}が真の{name}なら、今日吊ると今夜の仕事ができない。席{t}を先に考えたい。"
    if a.kind == "inspect":
        request = (f"席{a.probe}を占いたい" if a.witness == view.seat
                   else f"席{a.witness}に席{a.probe}を占ってほしい")
        return f"席{other}を残して席{t}を先に吊るなら、{request}。そこが●なら明日の候補にしたい。"
    if a.kind == "delay":
        return f"席{other}を吊って狐勝ちになる内訳が残ってる。先に席{t}を検討しよう。"
    if a.kind == "question":
        detail = f"席{other}に{fact}。" if fact else ""
        if not detail and t in stories:
            detail = f"席{t}の{NAMES[stories[t][-1].role]}COをどう見る？ "
        return f"{detail}席{other}より席{t}を先に吊る理由は？ 明日何を確かめたい？"
    if a.kind == "survive":
        _, slots = public_margin(public(view))
        count = str(slots[0]) if len(slots) == 1 else f"{slots[0]}〜{slots[-1]}"
        board = _board(public(view))
        reason = (f"席{other}を先に吊ると狐勝ちが怖い。" if board[other].fox_risk > board[t].fox_risk+.05
                  else f"席{other}より席{t}の方が狼を減らせそう。" if board[t].wolf > board[other].wolf
                  else "狼と人間が同数になる場合と狐が残る場合を考えた。")
        return (f"夜に人間が一人ずつ減るなら、吊りは今日を含めて目安{count}回。"
                + reason + f"次の投票までに村が負ける危険を抑えたいから席{t}を推すよ。")
    if a.kind == "pressure":
        if deliberating.get() and (detail := deliberation.citation(view, t)):
            return detail + f"席{other}より席{t}を先に疑ってる。"
        if any(sign for _, sign in reports):
            return f"席{t}には{fact}。●を重く見て席{other}より席{t}を先に疑ってる。"
        same = [i for i, cs in stories.items() if i in view.alive - {t} and t in stories
                and cs[-1].role == stories[t][-1].role]
        if same:
            return f"席{t}と席{same[0]}が同じ役を名乗ってる。席{other}より先に席{t}の申告を疑ってる。"
        return f"席{other}より席{t}を疑ってる。席{t}を残すなら、どうやって見極める？"
    raise ValueError("unknown argument")


def _prefer(view, options, belief):
    own = dict(view.known_roles)
    actor = view.seat
    role = own[actor]
    board = routes(view, belief)
    heard = adjustment(view, belief, board)
    def score(a):
        r = board[a.target]
        if role in (R.WOLF, R.SPY, R.MADMAN):
            return r.loss - belief.probability({a.target: R.WOLF}) - r.fox_risk
        if role is R.FOX:
            return r.fox_risk + r.loss
        if role is R.SLAVE and own.get(a.target) is R.NOBLE:
            return r.value + .4
        return r.value + heard.get(a.target, 0.)
    stories = records(view.events)
    own_reports = {c.target: c.is_wolf for c in stories.get(actor, ()) if c.role is R.SEER}
    candidates = [a for a in options if a.target != actor and own_reports.get(a.target) is not False and not (
        role in (R.WOLF, R.SPY) and own.get(a.target) is R.WOLF)]
    # Avoid advocating a plan that ignores one's own live black in this pair.
    black = [a for a in candidates if own_reports.get(a.target)]
    eligible = black or candidates
    if not eligible:
        return None
    # Evaluate an argument by its predicted consequence, not its repetition.
    def merit(a):
        t, other = board[a.target], board[a.alternative]
        return {"verify": t.reading, "preserve": other.loss-t.loss,
                "inspect": .45*t.scan, "delay": other.fox_risk-t.fox_risk,
                "pressure": .2*t.removal}.get(a.kind, 0.)
    if judging.get():
        audience = _board(public(view))
        # Evaluate silence against arguing for the best order. Do not pivot
        # to an inferior execution merely because it is easier to defend.
        best = max(map(score, eligible))
        feasible = [(judgment.speech_merit(view, a, board, audience), a)
                    for a in eligible if score(a) == best]
        if persuading.get() and (directed := persuasion.select(view, feasible)):
            return directed
        quality, chosen = max(feasible, key=lambda pair: (pair[0], merit(pair[1])))
        return chosen if quality > 0 else None
    return max(eligible, key=lambda a: (score(a), merit(a)))


def reconsider(view, number, old):
    """Reopen both orders after a public premise breaks, or abstain."""
    if len(_turns(view)) >= 5:
        return None
    pair = old.target, old.alternative
    board = _board(public(view))
    belief = infer(view)
    candidates = [a for t, other in (pair, pair[::-1]) if t != view.seat
                  for a in reasons(view, t, other, board, number)
                  if a.kind != "pressure" and not (
                      a.kind == "inspect" and a.witness != view.seat
                      and not belief.story_possible(a.witness))
                  and not (a.kind == "preserve" and other != view.seat
                           and not belief.story_possible(other))]
    return _prefer(view, candidates, belief) if candidates else None


def turn(view):
    """One opening plus an independent assessment. Human counterproposals reopen it."""
    turns = _turns(view)
    if view.minutes < 120 or len(turns) >= 5:
        return None
    if not turns or changed_topic(view, turns):
        pair = issue(view)
        if not pair or view.seat in pair:
            return None
        first, second = pair
        if view.participant in dict(ledger(view.events, view.day).votes):
            return Argument("question", first, second)
        return _prefer(view, choices(view), infer(view))
    last_number, last = turns[-1]
    if last.actor == view.seat:
        return None
    if len(turns) >= 3 and last.argument.kind != "question" and not any(e.actor == view.participant for _, e in turns[-2:]):
        return None
    options = choices(view)
    used = {(e.argument.target, e.argument.alternative, e.argument.kind) for _, e in turns}
    # A speaker can defend their own view, but must address the next premise.
    if any(e.actor == view.seat and e.argument.kind != "question" for _, e in turns):
        return None
    belief = infer(view)
    if judging.get() and last.argument.kind not in ("challenge", "question", "defend", "concede"):
        objection = judgment.challenge(view, last)
        personal = persuasion.personal_objection(view, last_number, last) if persuading.get() else None
        if personal and personal.concern == "motive" and objection:
            personal = None  # Prefer a concrete procedural fault.
        if (personal or objection) and view.seat not in (last.argument.target, last.argument.alternative):
            assessment = judgment.assess(view, belief, routes(view, belief), last_number, last)
            if not assessment.delta:
                return personal or Argument("challenge", last.argument.target, last.argument.alternative, reply_to=last_number)
    chosen = _prefer(view, options, belief)
    if not chosen:
        return None
    a = last.argument
    if len(turns) >= 2 and a.kind != "question" and last.actor != view.participant and chosen.target == a.target:
        return None
    return chosen if (chosen.target, chosen.alternative, chosen.kind) not in used else None


def statement(view, a):
    if isinstance(a, persuasion.Address):
        return persuasion.address_text(view, a, _statement(view, a))
    return _statement(view, a)


def _statement(view, a):
    turns = _turns(view)
    if a.kind in ("challenge", "defend", "concede"):
        return render(view, a)
    if not turns or a.kind == "question" or turns[-1][1].argument.kind in ("question", "challenge"):
        return render(view, a)
    previous = turns[-1][1]
    prev = previous.argument
    if judging.get() and previous.actor == prev.alternative and a.target != prev.target:
        return f"席{previous.actor}には自分を残す利点もある。別の根拠で考えよう。" + render(view, a)
    if a.target == prev.target:
        return "順番は賛成。" + render(view, a)
    stories = records(view.events)
    if prev.kind == a.kind == "inspect":
        if a.probe == prev.probe:
            return f"占い先は同意。だけど席{a.alternative}を残して席{a.target}を先に吊る方がいいと思う。"
        return f"席{prev.probe}より先に調べたい所がある。" + render(view, a)
    if prev.kind == a.kind == "verify":
        return "霊能で確かめるなら別の人を選びたい。" + render(view, a)
    if prev.kind == "verify":
        mediums = [i for i, cs in stories.items() if i in view.alive - {prev.target}
                   and cs[-1].role is R.MEDIUM]
        if len(mediums) > 1:
            return "霊能の結果も割れたら、どちらを信じる？ " + render(view, a)
    if prev.kind == "preserve" and a.kind == "preserve":
        return f"逆に席{a.alternative}が真だったら？ どちらを残すか、他の判定も見て決めたい。席{a.target}を先に考えるよ。"
    objection = {
        "survive": "吊り数の見積もりは襲撃や護衛でも変わるよ。",
        "verify": "霊能が明日残るとは限らないよ。",
        "inspect": "占いが明日まで生きてる保証はない。",
        "preserve": "騙りまで残す危険もあるよ。",
        "delay": "狐が残っている前提でいいの？",
        "pressure": "疑いだけでは決めたくない。",
    }
    return objection.get(prev.kind, "") + render(view, a)


def adjustment(view, belief, board=None):
    """Re-evaluate only articulated premises. Repetition never accumulates."""
    turns = _turns(view)
    if judging.get() and turns:
        rows = judgment.evaluate(view, belief, board or routes(view, belief), turns)
        return judgment.priorities(rows)
    if not any(e.argument.kind not in ("pressure", "question") for _, e in turns):
        return {}
    if board is None:
        board = routes(view, belief)
    result = {}
    # Changing sides replaces the speaker's earlier recommendation.
    latest = {e.actor: e for _, e in turns if e.argument.kind != "question"}
    for e in latest.values():
        a = e.argument
        if e.actor == view.seat or a.target == view.seat:
            continue
        t, other = board[a.target], board[a.alternative]
        if a.kind in ("question", "pressure"):
            continue
        if a not in reasons(view, t.target, other.target, _board(public(view)), a.reply_to):
            continue
        gain = {"verify": t.reading, "preserve": other.loss-t.loss,
                "inspect": t.scan, "delay": other.fox_risk-t.fox_risk}.get(a.kind, 0)
        if a.kind == "inspect":
            gain = scan_value(belief, a)
        # A concrete test can overturn a small difference, never an
        # arbitrarily bad removal. Count each prospective benefit once.
        if gain > 0 and t.value + .25*gain >= other.value and t.fox_risk < .30:
            result[t.target] = max(result.get(t.target, 0.), .25*gain)
    return result


def scan_value(belief, a):
    if planning.get():
        info = belief.horizon.information
        return (info(a.target, a.witness, R.SEER, a.probe) +
                info(a.target, a.witness, R.SEER, a.probe, raid=True))/2
    p = belief.probability({a.witness: R.SEER})
    if not p:
        return 0.
    return p*entropy(belief.probability({a.witness: R.SEER, a.probe: R.WOLF})/p)


def night_adjustment(view, belief):
    """An inspection proposal is conditional on the execution, never an order."""
    executed = next((e.executed for e in reversed(view.events)
                     if isinstance(e, Ballot) and e.day == view.day), None)
    if executed is None:
        return {}
    result = {}
    latest = {e.actor: (n, e.argument) for n, e in _turns(view)
              if not judging.get() or e.argument.kind not in ("question", "challenge")}
    if deliberating.get():
        latest = {actor: (n, e.argument) for actor, (n, e) in deliberation.latest(view.events, view.day).items()}
    claims = records(view.events).get(view.seat, ())
    if not claims or claims[-1].role is not R.SEER:
        return result
    for n, a in latest.values():
        if judging.get() and any(e.actor == view.seat and e.claim and (
                e.claim.retract or e.claim.role is not R.SEER or e.claim.target == a.probe)
                for e in ledger(view.events, view.day).speeches[n:]):
            continue
        if a.kind != "inspect" or a.witness != view.seat or a.target != executed or a.probe not in view.alive:
            continue
        # The execution already happened. Do not subtract its victim a second time.
        if deliberating.get():
            if not any(test["number"] == n for test in deliberation.tests(view, view.day)):
                continue
            gain = entropy(belief.probability({a.probe: R.WOLF}))
        else:
            gain = scan_value(belief, a)
        if gain > 0:
            result[a.probe] = .25*gain
    return result


def retrospective(view):
    """Check yesterday's test against the new public reports only."""
    if deliberating.get():
        cases = list(deliberation.outcomes(view))
        return max(cases, key=lambda row: bool(row["clash"]))["text"] if cases else None
    yesterday = view.day - 1
    executed = next((e.executed for e in reversed(view.events)
                     if isinstance(e, Ballot) and e.day == yesterday), None)
    if executed is None:
        return None
    stories = records(view.events)
    for e in reversed(ledger(view.events, yesterday).speeches):
        a = e.argument
        if not a or a.target != executed:
            continue
        if a.kind == "inspect":
            for claim in stories.get(a.witness, ()):
                if claim.role is R.SEER and claim.night == yesterday and claim.target == a.probe:
                    report = "●" if claim.is_wolf else "○"
                    return f"昨日の案で確認したかった席{a.probe}に、席{a.witness}が{report}。この占いを信じていいか考えよう。"
        if a.kind == "verify":
            observations = [(i, c.is_wolf) for i, cs in stories.items() for c in cs
                            if c.role is R.MEDIUM and c.target == executed and c.night == yesterday]
            for i, sign in observations:
                for j, report in _reports(stories, executed):
                    if sign != report:
                        return f"昨日の席{executed}吊りで、席{i}の霊能結果と席{j}の占いが食い違った。両方は信じられないよ。"
            if observations and _reports(stories, executed):
                return f"昨日吊った席{executed}の霊能結果は占いと一致。ただ、騙りでも結果は合わせられるよ。"
    return None
