"""前版の特殊A・シード32を4日目の占い報告まで再生し、各席の判断を比べる。"""

from momokuri import Claim, Game, Role, decide, infer, propose_nomination


def position() -> Game:
    """Reconstruct the old match before today's nominations, without rerunning its AI."""
    g = Game("A", roles=(
        Role.VILLAGER, Role.SEER, Role.HUNTER, Role.VILLAGER, Role.BAT,
        Role.WOLF, Role.MADMAN, Role.FOX, Role.WOLF, Role.SEER,
    ))

    def readings(*reports):
        for actor, target, black in reports:
            g.claim(actor, Claim(Role.SEER, g.day - 1, target, black))

    def ballot(nominations, targets):
        for actor, target in nominations:
            g.nominate(actor, target, f"席{target}を提案")
        for actor, target in zip(sorted(g.alive), targets, strict=True):
            g.vote(actor, target)

    g.resolve_night(divinations={1: 2, 9: 5})
    readings((1, 2, False), (7, 9, True), (6, 8, False), (9, 5, True), (5, 8, False))
    ballot([(2, 9), (4, 9), (1, 5), (7, 9), (9, 7), (5, 9)], [3, 5, 5, 5, 7, 1, 2, 6, 5])
    g.resolve_night(attack=1, divinations={1: 6, 9: 4}, guards={2: 1})
    readings((6, 7, True), (7, 2, False), (1, 6, False), (9, 4, False))
    ballot([(6, 7), (7, 6), (2, 7), (1, 9), (9, 7)], [3, 3, 9, 6, 7, 3, 3, 6])
    g.resolve_night(attack=4, divinations={1: 8, 9: 1}, guards={2: 6})
    readings((7, 6, False), (6, 1, False), (1, 8, True), (9, 1, False))
    return g


def main() -> None:
    game = position()
    for seat in (1, 2, 9):
        view = game.view(seat)
        belief = infer(view)
        risk = belief.execution_risks()[8]
        proposal = propose_nomination(view)
        choice = decide(view, samples=64, seed=0)
        print(f"【席{seat}の視点】")
        print(f"席8が狼 {belief.probability({8: Role.WOLF}):.1%}　"
              f"席8の処刑で即狐勝ち {risk.fox_win:.1%}　席7が狐 {belief.probability({7: Role.FOX}):.1%}")
        print("提案　" + (proposal[1] if proposal else "保留"))
        print(f"この時点の投票案　席{choice.target}")


if __name__ == "__main__":
    main()
