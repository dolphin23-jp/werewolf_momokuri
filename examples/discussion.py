"""特殊Bの固定投票で、占い報告を支持した村人が翌朝見直す過程をたどる。"""

from examples.strategy import public_log
from momokuri import Claim, Game, Role, infer, propose_plan, recall


def position() -> Game:
    """The opening CO, night orders and ballots are scripted. Proposals come from the AI."""
    game = Game("B", seed=0, roles=(
        Role.VILLAGER, Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER,
        Role.MEDIUM, Role.MADMAN, Role.NOBLE, Role.VILLAGER, Role.SLAVE,
    ))
    game.resolve_night(divinations={4: 3})
    game.claim(1, Claim(Role.SEER, 1, 2, True))
    for actor in (1, 3):
        plan = propose_plan(game.view(actor))
        game.nominate(actor, plan.target, plan.text, trust=plan.trust)
    for actor, target in enumerate((8, 8, 2, 2, 2, 8, 8, 2, 8), 1):
        game.vote(actor, target)
    game.resolve_night(attack=4, divinations={4: 1})
    return game


def main():
    game = position()
    view = game.view(3)
    previous = recall(view).outlooks[-1]
    current = infer(view)
    proposal = propose_plan(view)
    game.challenge(3, proposal.reason, recall=True)
    print("【特殊B　公開ログ】")
    print(*public_log(game.view(), detail=True), sep="\n")
    print("【席3だけが見られる推理の変化】")
    print(f"席1の報告が成立する確率　{dict(previous.credibility)[1]:.1%} → {current.credibility()[1]:.1%}")
    print(f"席1を人外と見る確率　{dict(previous.suspicion)[1]:.1%} → {current.hostility(1):.1%}")


if __name__ == "__main__":
    main()
