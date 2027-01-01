import unittest
from random import Random

from momokuri import Game, Role, infer
from tests import test_playthrough


class RecordedGame(Game):
    """Save views before the end-of-game reveal, including dead players' views."""

    def __init__(self, variant, **settings):
        super().__init__(variant, **settings)
        self.mornings = []
        self.last_private = []

    def resolve_night(self, **orders):
        super().resolve_night(**orders)
        if self.outcome is None:
            self.mornings.append(self.view())
            self.last_private = [self.view(i) for i in range(10)]


class InferenceGameTests(unittest.TestCase):
    def test_truth_survives_legal_histories(self):
        # Seeds exercise a double death, substitution, revival and spy departure.
        for variant, seed in (("A", 9), ("B", 0), ("C", 10), ("F", 7)):
            game = RecordedGame(variant, seed=seed)
            test_playthrough.PlaythroughTests().play(game, Random(1000 + seed))
            self.assertEqual(len(game.last_private), 10)
            truth = dict(enumerate(game.roles))
            for view in game.mornings + game.last_private:
                with self.subTest(variant=variant, day=view.day, seat=view.seat):
                    result = infer(view)
                    self.assertGreater(result.count, 0)
                    self.assertTrue(result.allows(truth))
                    if view.seat is not None:
                        self.assertAlmostEqual(result.probability({view.seat: truth[view.seat]}), 1)
                    elif view is game.mornings[-1]:
                        self.check_marginals(result, game.roles)

    def check_marginals(self, result, roles):
        rows = [result.distribution(i) for i in range(10)]
        for row in rows:
            self.assertAlmostEqual(sum(row.values()), 1)
            self.assertTrue(all(0 <= p <= 1 for p in row.values()))
        self.assertEqual(rows[0][Role.WOLF], 0)
        for role in Role:
            if role not in (Role.MADMAN, Role.SPY):
                self.assertAlmostEqual(sum(row[role] for row in rows), roles.count(role))
        self.assertAlmostEqual(sum(row[Role.MADMAN] + row[Role.SPY] for row in rows), 1)
