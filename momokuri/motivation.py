"""Competing explanations of public behaviour. These are forecast scenarios,
never additional evidence about cards, hidden votes or access to AI plans.
"""
from dataclasses import dataclass
from functools import lru_cache

from .claims import records
from .events import Ballot, DialogueKind as K, ReasonKind, Speech, VoteReason
from .roles import Role
from .positions import ledger
from .votes import intervention, pivotal


@dataclass(frozen=True)
class RecordOfVote:
    day: int
    number: int
    promised: int
    cast: int
    saved: bool
    news: str | None
    returned: int | None

    def fact(self):
        lead = f"{self.day}日目#{self.number}で席{self.promised}に投票すると言って"
        if self.cast == self.promised:
            return lead + "、初票も同じだった。"
        line = lead + f"、初票は席{self.cast}だった。"
        if self.news:
            return line + f"途中で{self.news}の判定が出た。"
        if self.returned:
            return line + f"第{self.returned}回は宣言先に戻した。"
        if self.saved:
            return line + f"宣言通りなら席{self.promised}が単独最多だった。"
        return line


@dataclass(frozen=True)
class Reading:
    speaker: int
    number: int
    declared: int
    mode: str
    fact: str
    rival: str
    reliance: float
    conflict: int | None = None
    alternative: int | None = None

    @property
    def uncertain(self):
        return self.reliance < 1

    def probe(self):
        if self.conflict:
            return f"席{self.speaker}、{self.fact}宣言を変える？ それとも席{self.declared}に入れる理由が別にある？"
        return (f"席{self.speaker}、{self.fact}今日は席{self.declared}に入れるつもり？ "
                "ほかの人の反応を見たいだけ？")


def history(events, day, actor):
    """One effective promise per completed day, seen at its first reveal."""
    for index, b in enumerate(events):
        if not isinstance(b, Ballot) or b.day >= day or b.round != 1:
            continue
        prefix = events[:index]
        book = ledger(prefix, b.day)
        n = dict(book.votes).get(actor)
        cast = dict(b.votes).get(actor)
        if not n or cast is None:
            continue
        intended = book.speeches[n-1].nomination
        saved, news = False, None
        if intended != cast:
            reason = VoteReason(ReasonKind.MISMATCH, b.day, 1, actor, cast, intended)
            news = intervention(reason, prefix)
            saved = pivotal(reason, (b,))
        returned = next((x.round for x in events[index+1:] if isinstance(x, Ballot)
                         and x.day == b.day and x.round > 1 and dict(x.votes).get(actor) == intended), None)
        yield RecordOfVote(b.day, n, intended, cast, saved, news, returned)


def _conflict(events, day, book, actor, t):
    """A vote against someone trusted is possible, e.g. a suspected helper.
    Check that the report was already available when it was endorsed.
    """
    stories = records(events)
    earlier = records(e for e in events if isinstance(e, Speech) and e.day < day)
    opinions = {}
    position = None
    for n, e in enumerate(book.speeches, 1):
        if e.claim and (e.claim.retract or e.actor not in stories
                        or e.claim.role != stories[e.actor][-1].role):
            opinions.pop(e.actor, None)
            earlier.pop(e.actor, None)
        if e.actor != actor:
            continue
        msg = e.dialogue
        if msg and msg.kind in (K.SUPPORT, K.SUSPECT):
            opinions[msg.target] = (n, msg.kind == K.SUPPORT)
        if e.trust is not None:
            opinions[e.trust] = (n, True)
        a = e.argument
        if a and a.kind not in ("question", "defend", "challenge"):
            position = (n, a) if a.kind != "concede" else None
    candidates = []
    for i, (n, support) in opinions.items():
        if not support:
            continue
        if i == t:
            candidates.append((n, f"#{n}では席{t}を支持している。", None))
        elif any(c.role == Role.SEER and c.target == t and c.is_wolf is False
                 and (c in earlier.get(i, ()) or any(e.actor == i and e.claim == c for e in book.speeches[:n]))
                 for c in stories.get(i, ())):
            candidates.append((n, f"#{n}では席{t}に○を出した席{i}を支持している。", None))
    if position and position[1].alternative == t:
        n, a = position
        candidates.append((n, f"#{n}では席{t}を残して席{a.target}を先に吊る案を出した。", a.target))
    return max(candidates, default=None)


@lru_cache(maxsize=256)
def read(events, day, actor):
    """Weight of taking a declaration literally. Policy weights, not calibrated odds."""
    book = ledger(events, day)
    n = dict(book.votes).get(actor)
    if not n:
        return None
    t = book.speeches[n-1].nomination
    conflict = _conflict(events, day, book, actor, t)
    if conflict:
        k, fact, alt = conflict
        # A renewed commitment is better evidence of intent than the older
        # opinion. A repetition never adds a separate independent signal.
        if k > n:
            return Reading(actor, n, t, "宣言と別の意向", f"#{n}では席{t}に投票すると言った。"+fact,
                           "心変わりや反応を見るブラフ、狼以外を狙う投票も考えられる。", .35, k, alt)
    prior = list(history(events, day, actor))
    if not prior:
        return None
    last = prior[-1]
    if last.news:
        return Reading(actor, n, t, "新情報による変更の余地", last.fact(),
                       "判定を受けて変えた可能性があり、不一致を割り引きの理由にしない。", 1.)
    if last.promised == last.cast:
        return Reading(actor, n, t, "宣言を実行", last.fact(),
                       "今回は別の狙いがある可能性も残す。", 1.)
    if last.returned:
        return Reading(actor, n, t, "再投票で宣言先に戻した", last.fact(),
                       "初票だけでは、相手を救おうとしたとは言いにくい。", 1.)
    if last.saved and last.promised == t:
        return Reading(actor, n, t, "対立を装った擁護の疑い", last.fact(),
                       "仲間への疑いを演出した可能性と、投票直前に考え直した可能性がある。", .30)
    return Reading(actor, n, t, "宣言後の票変更", last.fact(),
                   "票を誘った可能性も、単に考え直した可能性もある。", .55 if last.saved else .75)


@dataclass(frozen=True)
class Interest:
    kind: str
    fact: str
    rival: str
    challenge: str


def interest(events, day, actor, a):
    """What would the speaker gain if this order passed? Only public witnesses."""
    t, o = a.target, a.alternative
    book = ledger(events, day)
    n = dict(book.votes).get(actor)
    if n and book.speeches[n-1].nomination == o:
        return Interest("投票と進行案の食い違い", f"#{n}で席{o}に投票すると言っている。",
                        "考え直したか、票を別方向に誘った可能性がある。",
                        f"席{o}を残す案なのに宣言が違うよ。席{t}を先にする根拠は？")
    past_votes = {h.day:h for h in history(events, day, actor)}
    for b in reversed(events):
        if not isinstance(b, Ballot) or b.day >= day:
            continue
        if dict(b.votes).get(actor) == o:
            break  # later action against the beneficiary weakens a rescue story
        past = past_votes.get(b.day)
        if b.round == 1 and past and past.saved and past.promised == o and not past.news:
            return Interest("再び同じ人を残す", past.fact(),
                            "一貫して村と見ているか、対立を装って救った可能性がある。",
                            f"また席{o}を残すのはなぜ？ 席{t}を先にする別の根拠を聞きたい。")
    claims = records(events)
    if actor == o:
        return Interest("自己防衛", f"席{actor}自身が処刑を免れる。",
                        "本当に村の能力を守りたい場合と、吊り逃れが重なる。",
                        f"自分の申告に頼らずに席{t}を先にする理由を聞かせて。")
    if any(c.role == Role.SEER and c.target == actor and c.is_wolf for c in claims.get(t, ())):
        return Interest("告発者の排除", f"席{t}は席{actor}に●を出した。",
                        "偽占いへの反撃と、告発を封じたい誘導の両方がある。",
                        f"反撃以外に席{t}を吊る利点はある？")
    if any(c.role == Role.SEER and c.target == o and c.is_wolf is False for c in claims.get(actor, ())):
        return Interest("自分の○の保護", f"席{o}は席{actor}が出した○だ。",
                        "判定への自信と、囲いを維持する誘導の両方がある。",
                        f"その○を前提にせず、席{t}を先にする理由はある？")
    return None


def snapshot(view, items):
    """Freeze both public forecasts on exactly the same pre-vote prefix."""
    from .perspective import perspective
    if not items:
        return []
    typical, guarded = perspective(view, literal=True), perspective(view, learned=False)
    return [dict(day=view.day, speaker=r.speaker, ref=r.number, mode=r.mode, fact=r.fact,
                 rival=r.rival, target=r.declared, literal=typical.observer(r.speaker).votes[r.declared],
                 forecast=guarded.observer(r.speaker).votes[r.declared])
            for r in items]


def at_ballot(view):
    return snapshot(view, [r for i in sorted(view.alive) if (r := read(view.events, view.day, i))])


def review(events, forecasts):
    first = {e.day: dict(e.votes) for e in events if isinstance(e, Ballot) and e.round == 1}
    rows = []
    for p in forecasts:
        day, actor = p["day"], p["speaker"]
        row = dict(p, actual=first.get(day, {}).get(actor))
        if "question" in p:
            book = ledger(events, day)
            n = dict(book.votes).get(actor)
            if not n:
                row["reply"] = "投票宣言を撤回"
            elif n > p["question"]:
                t = book.speeches[n-1].nomination
                row["reply"] = "同じ候補を再宣言" if t == p["target"] else f"席{t}に宣言を変更"
            else:
                row["reply"] = "宣言の更新なし"
        rows.append(row)
    return rows


def request_concern(events, day, actor, target):
    """A vote request is never the sender's own vote. Identify a public
    incentive to split or divert votes without assigning guilt.
    """
    book = ledger(events, day)
    n = dict(book.votes).get(actor)
    if n and (own := book.speeches[n-1].nomination) != target:
        return (f"#{n}では席{own}に入れると言ったよね。私に席{target}を頼むと票が割れる。"
                "どちらを先に吊りたいの？")
    if any(c.role == Role.SEER and c.target == actor and c.is_wolf
           for c in records(events).get(target, ())):
        return f"席{target}はあなたに●を出している。反撃したいのは分かるけど、ほかに根拠はある？"
    r = read(events, day, actor)
    if r and r.uncertain:
        return r.fact + f"本当に席{target}に票を集めたいの？"
    return None
