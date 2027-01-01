"""特殊Bの偽装対立を、相談を聞けない村人の視点で追う。"""

from examples.strategy import public_log
from momokuri import Game, Role, Speech, Tactic, View, infer, propose_nomination


def compare(view: View) -> None:
    """公開の指名で対立した二人に注目し、ライン推理だけを切り替える。"""
    first = next(e for e in view.events if isinstance(e, Speech) and e.nomination is not None)
    a, b = first.actor, first.nomination
    before, after = infer(view, use_lines=False), infer(view)
    print(f"【{view.day}日目　席{view.seat}の推理　ライン考慮なし → あり】")
    for line in after.lines:
        print("  " + line.reason)
    pair = tuple(sorted((a, b)))
    print(f"  席{a}と席{b}がともに狼　"
          f"{before.wolf_pairs()[pair]:.1%} → {after.wolf_pairs()[pair]:.1%}")
    print(f"  席{a}が狼だと仮定したとき、相方が席{b}　"
          f"{before.wolf_partners(a)[b]:.1%} → {after.wolf_partners(a)[b]:.1%}")


def main() -> None:
    game = Game("B", seed=0, roles=(
        Role.VILLAGER, Role.WOLF, Role.WOLF, Role.NOBLE, Role.SEER,
        Role.MEDIUM, Role.MADMAN, Role.VILLAGER, Role.VILLAGER, Role.SLAVE,
    ))
    game.whisper(1, "明日はお互いを疑ってみよう。", play=Tactic.FEUD)
    game.resolve_night(divinations={4: 3})
    for actor in (1, 2):
        proposal = propose_nomination(game.view(actor))
        if proposal is None:
            raise RuntimeError(f"席{actor}の投票提案を生成できませんでした。")
        game.nominate(actor, *proposal)

    print("【特殊B　偽装対立の実演】")
    print("狼同士が夜に相談し、昼の発言をAIが生成。村人の席7には相談の内容は見えません。")
    observer = game.view(7)
    opening = list(public_log(observer, detail=True))
    print(*opening, sep="\n")
    compare(observer)

    print("【開票】")
    print("二人が互いへの投票を避けた場合を再現するため、全員の投票先を固定しています。")
    for actor, target in enumerate((6, 8, 6, 6, 8, 8, 8, 6, 6), start=1):
        game.vote(actor, target)
    game.resolve_night(attack=4, divinations={4: 1})
    observer = game.view(7)
    print(*list(public_log(observer, detail=True))[len(opening):], sep="\n")
    compare(observer)


if __name__ == "__main__":
    main()
