"""特殊Bで、投票宣言と実際の一票が食い違った翌朝の推理を比べる。"""

from collections import Counter

from momokuri import Ballot, Claim, Dawn, Game, Role, Speech, VoteReason, infer, propose_statement


def position() -> Game:
    """2日目の議論と開票を再現し、3日目の発言前で止める。"""
    game = Game("B", roles=(
        Role.VILLAGER, Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER,
        Role.MEDIUM, Role.MADMAN, Role.NOBLE, Role.VILLAGER, Role.SLAVE,
    ), seed=0)
    game.resolve_night(divinations={4: 3})
    game.claim(1, Claim(Role.SEER, 1, 2, True))
    game.speak(2, "私に黒？　ほかに占いが出ないなら、初日が占いだったのかも。")
    game.speak(8, "潜ってる占い師がいるなら今出て。対抗がいなきゃ席2を吊るよ。")
    game.speak(7, "狩人がいないのに占いを出したがるの？　席8は噛み先を探してるように見える。")
    game.nominate(1, 2, "私が占って黒だった席2に投票するよ。")
    for voter, target in enumerate((8, 8, 2, 2, 2, 8, 8, 2, 8), start=1):
        game.vote(voter, target)
    game.resolve_night(attack=4, divinations={4: 1})
    return game


def main() -> None:
    game = position()
    print("【特殊B　公開ログ】")
    for event in game.view().events:
        if isinstance(event, Dawn):
            print(f"{event.day}日目の朝　行方不明 " + "・".join(f"席{i}" for i in event.missing))
        elif isinstance(event, Speech):
            print(f"席{event.actor}　{event.text}")
        elif isinstance(event, Ballot):
            print("開票　" + "　".join(f"{i}→{t}" for i, t in event.votes))
            votes = Counter(t for _, t in event.votes)
            print(f"席2が{votes[2]}票、席8が{votes[8]}票で席{event.executed}を処刑。")

    view = game.view(3)
    print("【3日目　席3の推理】")
    for label, belief in (
        ("投票行動を考慮しない", infer(view, use_votes=False)),
        ("投票行動を考慮する", infer(view)),
    ):
        print(f"{label}　配役候補 {belief.count:,}通り")
        print(f"  席1の占い報告が成立 {belief.credibility()[1]:.1%}　"
              f"席1が狼 {belief.probability({1: Role.WOLF}):.1%}　"
              f"席1・2がともに狼 {belief.probability({1: Role.WOLF, 2: Role.WOLF}):.1%}")
    proposal = propose_statement(view)
    if isinstance(proposal, VoteReason):
        game.challenge(3, proposal)
    elif proposal is not None:
        game.nominate(3, *proposal)
    if proposal is not None:
        print("席3の公開発言　" + game.view().events[-1].text)


if __name__ == "__main__":
    main()
