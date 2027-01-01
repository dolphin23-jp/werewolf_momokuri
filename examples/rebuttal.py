"""特殊Bで、初票の食い違いを指摘された席が再投票を根拠に反論する。"""

from examples.strategy import public_log
from momokuri import (
    Game, Role, infer, propose_claim, propose_nomination, propose_reaction, propose_rebuttal,
    vote_reasons,
)


def position() -> Game:
    """席1の一票だけが変わる再投票を経て、3日目の朝まで進める。"""
    game = Game("B", roles=(
        Role.VILLAGER, Role.VILLAGER, Role.WOLF, Role.VILLAGER, Role.SEER,
        Role.MEDIUM, Role.MADMAN, Role.NOBLE, Role.WOLF, Role.SLAVE,
    ), seed=0)
    game.resolve_night(divinations={4: 2})
    game.claim(4, propose_claim(game.view(4)))
    game.nominate(1, *propose_nomination(game.view(1)))
    for vote_by_seat_one in (6, 2):
        targets = (vote_by_seat_one, 8, 2, 2, 2, 8, 8, 2, 8)
        for actor, target in enumerate(targets, start=1):
            game.vote(actor, target)
    game.resolve_night(attack=4, divinations={4: 8})
    return game


def main() -> None:
    game = position()
    reason, = vote_reasons(game.view(7).events)
    game.challenge(7, reason)
    before = {seat: infer(game.view(seat)) for seat in (3, 5)}
    reply = propose_rebuttal(game.view(reason.actor))
    if reply is None:
        raise RuntimeError("再投票を根拠にした反論が生成されませんでした。")
    game.rebut(reason.actor, reply)
    reaction = propose_reaction(game.view(3))
    if reaction:
        game.speak(3, reaction)

    print("【特殊B　公開ログ】")
    for line in public_log(game.view(), detail=True):
        print(line)
    print("【席1への見立て　反論前 → 反論後】")
    for seat, prior in before.items():
        after = infer(game.view(seat))
        old, new = prior.distribution(1), after.distribution(1)
        print(f"席{seat}の視点　人狼 {old[Role.WOLF]:.1%} → {new[Role.WOLF]:.1%}　"
              f"狂人 {old[Role.MADMAN]:.1%} → {new[Role.MADMAN]:.1%}　"
              f"配役候補 {prior.count:,} → {after.count:,}通り")


if __name__ == "__main__":
    main()
