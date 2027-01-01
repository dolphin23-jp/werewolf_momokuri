"""特殊Fの同じ夜から、スパイの選択だけを変えて勝敗を比較する。"""

from momokuri import Game, Role

ROLES = (
    Role.FOX, Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER,
    Role.MEDIUM, Role.HUNTER, Role.HUNTER, Role.VILLAGER, Role.SPY,
)


def ballot(game: Game, target: int) -> None:
    for voter in sorted(game.alive):
        game.vote(voter, 1 if voter == target else target)


def play(depart: bool) -> Game:
    game = Game("F", roles=ROLES, seed=42)
    game.resolve_night(divinations={4: 1})  # 初日妖狐は生存
    ballot(game, 3)
    game.resolve_night(attack=5, divinations={4: 2}, guards={6: 7, 7: 6})
    ballot(game, 4)
    game.resolve_night(attack=8, guards={6: 7, 7: 6}, depart=depart)
    if game.outcome is None:
        # 翌日まで残れば、狐を処刑してから離脱する機会がある。
        ballot(game, 0)
        game.resolve_night(attack=6, guards={6: 7, 7: 6}, depart=True)
    return game


if __name__ == "__main__":
    print("特殊F　3日目の夜に狼2・狩2・村1・狐1・スパイ1が生存")
    for depart, label in ((True, "今夜離脱"), (False, "狐を処刑後に離脱")):
        result = play(depart).outcome
        print(f"{label} → {result.side.value} 勝利　勝者の席 {sorted(result.winners)}")
