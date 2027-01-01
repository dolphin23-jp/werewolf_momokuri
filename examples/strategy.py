"""AIだけで特殊A・B・C・Fを1局ずつ進め、公開ログを表示する。"""

from argparse import ArgumentParser
from collections import Counter
from collections.abc import Iterator
from random import Random

from momokuri import Ballot, Dawn, Decision, Game, Move, Phase, Side, View, decide


def play(
    variant: str, *, seed: int = 31, samples: int = 8,
    review: int | None = None, log: list[str] | None = None,
) -> Game:
    game = Game(variant, seed=seed)
    rng = Random(f"strategy:{seed}")
    for _ in range(200):  # Each night and each ballot count as one step.
        if game.phase is Phase.DAY:
            game.open_voting()

        # Collect every proposal before committing any order or vote.
        orders = {move: {} for move in Move}
        for seat in sorted(game.alive):
            view = game.view(seat)
            choice = decide(view, seed=rng.getrandbits(32), samples=samples)
            if choice is not None:
                orders[choice.kind][seat] = choice.target
                if seat == review and log is not None:
                    log.extend(decision_log(view, choice))

        if game.phase is Phase.NIGHT:
            # Sorted seats make the lowest living wolf the leader for this night.
            game.resolve_night(
                attack=next(iter(orders[Move.ATTACK].values()), None),
                divinations=orders[Move.DIVINE],
                guards=orders[Move.GUARD],
                revive=next(iter(orders[Move.REVIVE].values()), None),
                depart=any(t is not None for t in orders[Move.DEPART].values()),
            )
        else:
            votes = orders[Move.VOTE]
            if votes.keys() != game.alive:
                raise RuntimeError("全生存者の投票がそろっていません")
            for voter, target in votes.items():
                game.vote(voter, target)
        if game.phase is Phase.ENDED:
            return game
    raise RuntimeError("夜と投票の合計が200回に達しても決着しませんでした")


def public_log(view: View, *, detail: bool = False) -> Iterator[str]:
    def seats(ids):
        return "・".join(f"席{i}" for i in sorted(ids)) or "なし"

    for event in view.events:
        if isinstance(event, Dawn):
            revived = "" if event.revived is None else f"　蘇生 席{event.revived}"
            yield f"{event.day}日目の朝　行方不明 {seats(event.missing)}{revived}"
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
        "forced": "選択肢は1つ", "win": "個人勝利", "draw": "引き分け",
        "team": "所属陣営の勝利", "priority": "役職別の優先度", "tie": "同等の候補",
    }
    when = f"第{view.round}回" if decision.kind is Move.VOTE else "夜の"
    yield (f"{view.day}日目 {when}{names[decision.kind]}　内訳{decision.rosters:,}通り　"
           f"各{decision.samples}試行　判断基準は{criteria[decision.criterion]}")
    for i, opt in enumerate(decision.ranking):
        if decision.kind is Move.DEPART:
            label = "残留" if opt.target is None else "離脱"
        else:
            label = "見送り" if opt.target is None else f"席{opt.target}"
        marker = "◎" if i == 0 else "　"
        yield (f"{marker}{label}　個人勝利 {opt.win:.1%}　引き分け {opt.draw:.1%}　"
               f"陣営のみ勝利 {opt.team:.1%}　敗北 {opt.loss:.1%}　未決着 {opt.unfinished:.1%}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=list("ABCF"), help="指定した村のみ実行")
    parser.add_argument("--seed", type=int, default=31, help="対局の乱数シード")
    parser.add_argument("--samples", type=int, default=8, help="候補手ごとの初回試行数")
    parser.add_argument("--detail", action="store_true", help="得票数の代わりに各席の投票先を表示")
    parser.add_argument("--review", type=int, choices=range(10), help="終局後に指定席の予測を表示")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples は1以上の整数を指定してください")
    for variant in args.variant or "ABCF":
        print(f"【特殊{variant}】")
        review_log = []
        game = play(variant, seed=args.seed, samples=args.samples, review=args.review, log=review_log)
        for line in public_log(game.view(), detail=args.detail):
            print(line)
        if args.review is not None:
            print(f"【終局後の検討　席{args.review}　◎は選んだ手】")
            print("\n".join(review_log) or "行動なし")
        print()
