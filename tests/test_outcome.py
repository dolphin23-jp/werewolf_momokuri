import unittest

from momokuri.outcome import Outcome, Preference, Side, evaluate
from momokuri.roles import Role


# Seat 0 may survive or return. Seats 1 and 2 are wolves in all four villages.
CORE = (Role.WOLF, Role.WOLF, Role.VILLAGER, Role.VILLAGER, Role.SEER)
A = (Role.FOX, *CORE, Role.MADMAN, Role.HUNTER, Role.SEER, Role.BAT)
B = (Role.NOBLE, *CORE, Role.MADMAN, Role.MEDIUM, Role.VILLAGER, Role.SLAVE)
C = (Role.MAGICIAN, *CORE, Role.MADMAN, Role.HUNTER, Role.MEDIUM, Role.FOX)
F = (Role.FOX, *CORE, Role.HUNTER, Role.HUNTER, Role.MEDIUM, Role.SPY)


class OutcomeTests(unittest.TestCase):
    def check_board(self, roles, alive, side, winners, *, departed=(), team=()):
        result = evaluate(roles, frozenset(alive), frozenset(departed))
        scores = [Preference.LOSS] * len(roles)
        for i in team:
            scores[i] = Preference.TEAM
        for i in winners:
            scores[i] = Preference.WIN
        self.assertEqual(result, Outcome(side, frozenset(winners), tuple(scores)))

    def test_bat_counts_as_human_and_wins_with_any_side_if_alive(self):
        self.assertIsNone(evaluate(A, frozenset({1, 3, 9})))
        self.check_board(A, {1, 9}, Side.WOLVES, {1, 2, 6, 9})
        self.check_board(A, {3, 9}, Side.VILLAGE, {3, 4, 5, 7, 8, 9})
        self.check_board(A, {0, 3, 7, 9}, Side.FOX, {0, 9})
        self.check_board(A, {3, 7}, Side.VILLAGE, {3, 4, 5, 7, 8})

    def test_madman_counts_as_human_even_when_wolves_win(self):
        self.assertIsNone(evaluate(A, frozenset({1, 3, 6})))
        self.check_board(A, {1, 6}, Side.WOLVES, {1, 2, 6})

    def test_slave_needs_village_victory_and_dead_noble_even_after_own_death(self):
        self.check_board(B, {0, 3}, Side.VILLAGE, {0, 3, 4, 5, 7, 8}, team={9})
        self.check_board(B, {3, 4}, Side.VILLAGE, {0, 3, 4, 5, 7, 8, 9})
        self.check_board(B, {1, 9}, Side.WOLVES, {1, 2, 6})

    def test_draw_has_no_winners_even_with_live_bat_or_slave(self):
        for roles, alive in ((A, {1, 3, 9}), (B, {0, 1, 9})):
            self.assertEqual(
                evaluate(roles, frozenset(alive), draw=True),
                Outcome(Side.DRAW, frozenset(), (Preference.DRAW,) * 10),
            )
        self.assertLess(Preference.LOSS, Preference.TEAM)
        self.assertLess(Preference.TEAM, Preference.DRAW)
        self.assertLess(Preference.DRAW, Preference.WIN)

    def test_returning_wolf_can_end_game_at_parity(self):
        self.assertIsNone(evaluate(C, frozenset({0, 1, 3})))
        self.check_board(C, {0, 1, 2, 3}, Side.WOLVES, {1, 2, 6})
        self.check_board(C, {3, 4}, Side.VILLAGE, {0, 3, 4, 5, 7, 8})

    def test_spy_must_depart_before_wolf_win(self):
        self.assertIsNone(evaluate(F, frozenset({1, 2, 3, 4, 9})))
        self.check_board(F, {1, 2, 3, 4}, Side.WOLVES, {1, 2, 9}, departed={9})
        self.check_board(F, {1, 2, 3, 4}, Side.WOLVES, {1, 2}, team={9})
        self.check_board(F, {1, 2, 3, 9}, Side.WOLVES, {1, 2}, team={9})

    def test_fox_steals_parity_after_spy_departure(self):
        self.assertIsNone(evaluate(F, frozenset({0, 1, 2, 3, 4, 9})))
        self.check_board(F, {0, 1, 2, 3, 4}, Side.FOX, {0}, departed={9})
        self.check_board(F, {3, 4}, Side.VILLAGE, {3, 4, 5, 6, 7, 8}, departed={9})
