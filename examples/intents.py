"""特殊Bの固定局面で、同じ人をかばった後に吊り候補へ挙げた発言を検討する。"""

from examples.strategy import public_log
from momokuri import Claim, Game, Role, infer, propose_plan


def position() -> Game:
    """Fix the deal, reports, orders and votes. Each nomination comes from its speaker."""
    game = Game("B", seed=0, roles=(
        Role.VILLAGER, Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER,
        Role.MEDIUM, Role.MADMAN, Role.NOBLE, Role.VILLAGER, Role.SLAVE,
    ))

    def speak(seat):
        plan = propose_plan(game.view(seat))
        game.nominate(seat, plan.target, plan.text, trust=plan.trust, cites=plan.cites)

    game.resolve_night(divinations={4: 2})
    game.claim(4, Claim(Role.SEER, 1, 2, True))
    speak(1)
    for voter in sorted(game.alive):
        game.vote(voter, 4 if voter in (1, 8) else 8)
    game.resolve_night(attack=9, divinations={4: 3})
    for speaker in (4, 7, 1):
        speak(speaker)
    return game


def main():
    game = position()
    view = game.view(3)
    before, after = infer(view, use_intents=False), infer(view)
    question = propose_plan(view)
    game.nominate(3, question.target, question.text, cites=question.cites)
    print("【特殊B　公開ログ】")
    print(*public_log(game.view(), detail=True), sep="\n")
    print("【席3の推理　同じ局面で意図の推定を外した場合と加えた場合】")
    pair = {1: Role.WOLF, 2: Role.WOLF}
    print(f"席1と席2が両狼の確率　{before.probability(pair):.1%} → {after.probability(pair):.1%}")
    print(f"成立し得る配役数　{before.count:,}通り → {after.count:,}通り")


if __name__ == "__main__":
    main()
