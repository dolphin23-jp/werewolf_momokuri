import unittest
from random import Random

from momokuri import Game, Phase, Role


SEATS = frozenset(range(10))


class PlaythroughTests(unittest.TestCase):
    def test_seeded_games(self):
        for variant in "ABCF":
            for seed in range(30):
                with self.subTest(variant=variant, seed=seed):
                    self.play(Game(variant, seed=seed), Random(seed + 1000))

    def play(self, game, rng):
        def choose(seats):
            return rng.choice(sorted(seats))

        def actions(role):
            return {i: choose(alive - {i}) for i in sorted(alive) if game.roles[i] is role}

        nights = ballots = 0
        while game.phase is not Phase.ENDED:
            self.assertIsNone(game.outcome)
            alive = game.alive
            departed = game.departed
            wolves = {i for i in alive if game.roles[i] is Role.WOLF}
            humans = {i for i in alive if game.roles[i] not in (Role.WOLF, Role.FOX)}
            self.assertTrue(0 < len(wolves) < len(humans))

            if game.phase is Phase.NIGHT:
                nights += 1
                ballots = 0
                self.assertLessEqual(nights, 40)
                self.assertEqual(game.day, nights)
                active = {game.roles[i] for i in alive}
                dead = SEATS - alive - departed
                revive = None
                if nights >= 3 and Role.MAGICIAN in active and dead:
                    revive = choose(dead)
                game.resolve_night(
                    attack=None if nights == 1 else choose(alive - wolves),
                    divinations=actions(Role.SEER),
                    guards=actions(Role.HUNTER) if nights >= 2 else {},
                    revive=revive,
                    depart=nights >= 2 and Role.SPY in active and rng.random() < 0.5,
                )
                if game.alive - alive:
                    self.assertEqual(game.alive - alive, {revive})
                self.assertIn(game.phase, (Phase.DAY, Phase.ENDED))
            else:
                ballots += 1
                self.assertLessEqual(ballots, 4)
                self.assertIn(game.phase, (Phase.DAY, Phase.VOTING))
                for voter in sorted(alive):
                    game.vote(voter, choose(alive - {voter}))
                self.assertIn(game.phase, (Phase.NIGHT, Phase.VOTING, Phase.ENDED))
                self.assertLessEqual(game.alive, alive)
                self.assertEqual(game.departed, departed)
                draw = game.outcome is not None and not game.outcome.winners
                if game.phase is Phase.VOTING or draw:
                    self.assertEqual(game.alive, alive)
                else:
                    self.assertEqual(len(alive - game.alive), 1)

            self.assertLessEqual(game.alive | game.departed, SEATS)
            self.assertTrue(game.alive.isdisjoint(game.departed))
            self.assertLessEqual(departed, game.departed)
            self.assertTrue(all(game.roles[i] is Role.SPY for i in game.departed))

        self.assertIsNotNone(game.outcome)
        self.assertEqual(len(game.outcome.preferences), 10)
        self.assertLessEqual(game.outcome.winners, SEATS)
