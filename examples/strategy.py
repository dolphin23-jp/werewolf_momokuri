"""AIだけで特殊A・B・C・Fを1局ずつ進め、公開ログを表示する。"""

from argparse import ArgumentParser
from collections import Counter
from collections.abc import Iterator

from momokuri import Ballot, Dawn, Decision, Game, Howl, Move, Side, Speech, View, decide
from momokuri import IntentKind, autoplay, infer


def play(
    variant: str, *, seed: int = 31, samples: int = 8,
    review: int | None = None, log: list[str] | None = None, talk: bool = True,
) -> Game:
    def observe(view: View, choice: Decision) -> None:
        if view.seat == review and log is not None:
            log.extend(decision_log(view, choice))
            if choice.kind is Move.VOTE and view.round == 1:
                belief = infer(view)
                pairs = sorted(belief.wolf_pairs().items(), key=lambda item: -item[1])
                log.append("  最初の狼ペア候補　" + "　".join(
                    f"席{a}と席{b} {p:.1%}" for (a, b), p in pairs[:3]
                ))
                executed = next((b.executed for b in reversed(view.events)
                                 if isinstance(b, Ballot) and b.executed is not None), None)
                if executed is not None:
                    partners = belief.wolf_partners(executed)
                    if partners:
                        ranked = sorted(partners.items(), key=lambda item: -item[1])
                        log.append(f"  処刑された席{executed}が狼なら、相方候補　" + "　".join(
                            f"席{i} {p:.1%}" for i, p in ranked[:3]
                        ))

    return autoplay.play(variant, seed=seed, samples=samples, talk=talk, observe=observe, choose=decide)


def public_log(view: View, *, detail: bool = False) -> Iterator[str]:
    def seats(ids):
        return "・".join(f"席{i}" for i in sorted(ids)) or "なし"

    for event in view.events:
        if isinstance(event, Dawn):
            revived = "" if event.revived is None else f"　蘇生 席{event.revived}"
            yield f"{event.day}日目の朝　行方不明 {seats(event.missing)}{revived}"
        elif isinstance(event, Speech):
            yield f"  席{event.actor}　{event.text}"
        elif isinstance(event, Howl):
            yield f"{event.night}日目の夜　アオーン…"
        elif isinstance(event, Ballot):
            if detail:
                votes = " ".join(f"{i}→{t}" for i, t in event.votes)
            else:
                counts = Counter(t for _, t in event.votes)
                votes = " ".join(f"席{i} {n}票" for i, n in counts.most_common())
            result = "同票" if event.executed is None else f"席{event.executed}を処刑"
            yield f"{event.day}日目 第{event.round}回投票　{votes}　{result}"

    outcome = view.outcome
    if outcome is not None:
        if outcome.side is Side.DRAW:
            yield "終局　引き分け"
        else:
            side = {Side.VILLAGE: "村", Side.WOLVES: "人狼", Side.FOX: "妖狐"}[outcome.side]
            yield f"終局　{side}の勝利　個人勝者 {seats(outcome.winners)}"


def decision_log(view: View, decision: Decision) -> Iterator[str]:
    """Only for post-game review. Never feed these lines to another seat."""
    names = {
        Move.VOTE: "投票", Move.ATTACK: "襲撃案", Move.GUARD: "護衛",
        Move.DIVINE: "占い", Move.DEPART: "任務", Move.REVIVE: "蘇生",
    }
    criteria = {
        "staged": "演技で疑った相方への投票を回避",
        "certain": "確定した人外を優先",
        "commitment": "僅差のため提案先を優先",
        "fox_risk": "最後の狼を残して狐を優先",
        "forced": "選択肢は1つ", "win": "個人勝利", "draw": "引き分け",
        "team": "所属陣営の勝利", "priority": "役職別の優先度", "tie": "同等の候補",
    }
    when = f"第{view.round}回" if decision.kind is Move.VOTE else "夜の"
    yield (f"{view.day}日目 {when}{names[decision.kind]}　内訳{decision.rosters:,}通り　"
           f"各{decision.samples}試行　判断基準は{criteria[decision.criterion]}")
    if decision.credibility:
        yield "  申告と全報告が成立する確率　" + "　".join(
            f"席{i} {score:.1%}" for i, score in decision.credibility
        )
    if decision.kind is Move.VOTE and view.round == 1:
        motives = {IntentKind.DEFEND: "擁護", IntentKind.BUS: "身内切り", IntentKind.STEER: "議論誘導"}
        for read in decision.intents:
            action = (f"席{read.focus}を吊る提案" if read.kind is IntentKind.BUS else
                      f"席{read.focus}を疑う席{read.target}を吊る提案")
            yield (f"  席{view.seat}の推測　{read.day}日目の発言{read.number}で"
                   f"席{read.actor}が{action}。{motives[read.kind]}の可能性。")
        for read in decision.lines:
            a, b = read.pair
            shift = "上げる" if read.points > 0 else "下げる"
            yield f"  席{a}・席{b}の両狼の見込みを{shift}　{read.reason}"
    if decision.plan:
        yield f"  狐警戒　席{decision.plan.hold}を残し、席{decision.plan.target}を優先候補に"
    risks = dict(decision.risks)
    for i, opt in enumerate(decision.ranking):
        if decision.kind is Move.DEPART:
            label = "残留" if opt.target is None else "離脱"
        else:
            label = "見送り" if opt.target is None else f"席{opt.target}"
        marker = "◎" if i == 0 else "　"
        if opt.target in risks and view.variant != "B":
            risk = risks[opt.target]
            label += f"（処刑で即狐勝ち {risk.fox_win:.1%}、うち最後の狼 {risk.last_wolf:.1%}）"
        yield (f"{marker}{label}　個人勝利 {opt.win:.1%}　引き分け {opt.draw:.1%}　"
               f"陣営のみ勝利 {opt.team:.1%}　敗北 {opt.loss:.1%}　未決着 {opt.unfinished:.1%}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=list("ABCF"), help="指定した村のみ実行")
    parser.add_argument("--seed", type=int, default=31, help="対局の乱数シード")
    parser.add_argument("--samples", type=int, default=8, help="候補手ごとの初回試行数")
    parser.add_argument("--silent", action="store_true", help="昼の会話と狼の相談を省略")
    parser.add_argument("--detail", action="store_true", help="得票数の代わりに各席の投票先を表示")
    parser.add_argument("--review", type=int, choices=range(10), help="終局後に指定席の予測を表示")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples は1以上の整数を指定してください")
    for variant in args.variant or "ABCF":
        print(f"【特殊{variant}】")
        review_log = []
        game = play(variant, seed=args.seed, samples=args.samples, review=args.review,
                    log=review_log, talk=not args.silent)
        for line in public_log(game.view(), detail=args.detail):
            print(line)
        if args.review is not None:
            print(f"【終局後の検討　席{args.review}　◎は選んだ手】")
            print("\n".join(review_log) or "行動なし")
        print()
