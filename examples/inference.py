"""特殊Aで、同じ朝を見た参加者の推理を比べる。"""

from momokuri import Game, Role, infer

ROLES = (
    Role.VILLAGER, Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER,
    Role.SEER, Role.HUNTER, Role.MADMAN, Role.FOX, Role.BAT,
)


def show(game: Game) -> None:
    print(f"{game.day}日目　内訳候補と役職確率")
    for label, seat in (("公開情報", None), ("席4の視点", 4), ("席5の視点", 5), ("席1の視点", 1)):
        belief = infer(game.view(seat))
        wolf = belief.probability({1: Role.WOLF})
        fox = belief.probability({8: Role.FOX})
        both = belief.probability({4: Role.SEER, 5: Role.SEER})
        print(f"{label}　{belief.count:>7,}通り　席1狼 {wolf:6.1%}　"
              f"席8狐 {fox:6.1%}　席4・5両真 {both:6.1%}")


if __name__ == "__main__":
    game = Game("A", roles=ROLES, seed=42)
    game.resolve_night(divinations={4: 1, 5: 4})
    game.speak(4, "占いCO　席1●")
    game.speak(5, "占いCO　席4○")
    game.speak(7, "占いCO　席1○")
    show(game)
    for voter in sorted(game.alive):
        game.vote(voter, 2 if voter != 2 else 1)
    game.resolve_night(attack=6, divinations={4: 8, 5: 1}, guards={6: 4})
    print("席2を処刑。翌朝は席6と席8が死亡。")
    show(game)
