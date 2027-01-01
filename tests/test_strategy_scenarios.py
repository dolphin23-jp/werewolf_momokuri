"""Decision examples from docs/ai-design.md, reached through normal gameplay."""

import unittest

from momokuri import Evidence, Game, Move, Rules, Side, decide
from tests.test_game import A, B, C, F, execute, swap


A2 = swap(A, 0, 8)
B1 = swap(B, 0, 3)
SPY = swap(F, 0, 6)


def noble_and_slave():
    g = Game("B", roles=B1, seed=0)
    g.resolve_night(divinations={4: 1})
    execute(g, 1)
    g.resolve_night(attack=4, divinations={4: 2})
    execute(g, 6)
    g.resolve_night(attack=5)
    return g


def spy_and_fox():
    g = Game("F", roles=SPY, seed=0)
    g.resolve_night(divinations={4: 1})
    execute(g, 7)
    g.resolve_night(attack=8, divinations={4: 2})
    execute(g, 4)
    return g


class StrategyScenarios(unittest.TestCase):
    def choice(self, view, kind, assumption=None):
        # Test a particular hypothesis independently of how players would
        # arrive at it. Never extract evidence from the controller or orders.
        evidence = () if assumption is None else (
            Evidence("assumption", dict(enumerate(assumption)), 60),
        )
        decision = decide(view, seed=0, samples=64, evidence=evidence)
        self.assertIsNotNone(decision)
        self.assertIs(decision.kind, kind)
        return decision.target, {option.target: option for option in decision.ranking}

    def test_a2_bat_can_finish_with_the_fox_while_village_must_stop_it(self):
        g = Game("A", roles=A2, seed=0)
        g.resolve_night(divinations={4: 1, 5: 7})
        execute(g, 1)
        g.resolve_night(attack=4, divinations={4: 2, 5: 3}, guards={6: 5})
        execute(g, 7)
        g.resolve_night(attack=5, divinations={5: 2}, guards={6: 3})
        self.assertEqual(g.alive, {2, 3, 6, 8, 9})
        g.open_voting()
        villager, _ = self.choice(g.view(3), Move.VOTE, A2)
        bat, _ = self.choice(g.view(9), Move.VOTE, A2)
        self.assertEqual(villager, 8)
        self.assertEqual(bat, 2)
        execute(g, bat)
        self.assertEqual(g.outcome.winners, {8, 9})

    def test_b1_slave_needs_the_noble_dead_before_the_last_wolf(self):
        g = noble_and_slave()
        self.assertEqual(g.alive, {2, 3, 7, 8, 9})
        g.open_voting()
        villager, _ = self.choice(g.view(7), Move.VOTE, B1)
        slave, _ = self.choice(g.view(9), Move.VOTE, B1)
        self.assertEqual(villager, 2)
        self.assertEqual(slave, 3)
        execute(g, slave)
        g.resolve_night(attack=7)
        execute(g, villager)
        self.assertIn(9, g.outcome.winners)

    def test_b2_slave_prefers_a_draw_to_a_team_only_win(self):
        g = noble_and_slave()
        execute(g, 7)
        g.resolve_night(attack=8)
        self.assertEqual(g.alive, {2, 3, 9})
        for _ in range(3):
            g.vote(3, 2)
            g.vote(2, 9)
            g.vote(9, 3)
        self.assertEqual(g.round, 4)
        # The slave knows the noble, so the remaining seat must be the wolf.
        # Only the first three ballots are available when forecasting the fourth.
        target, scores = self.choice(g.view(9), Move.VOTE)
        self.assertEqual(target, 3)
        self.assertGreater(scores[3].draw, scores[2].draw)
        self.assertGreater(scores[2].team, scores[3].team)
        g.vote(9, target)
        g.vote(3, 2)
        g.vote(2, 9)
        self.assertIs(g.outcome.side, Side.DRAW)

    def test_c1_reviving_the_wolf_forces_parity(self):
        g = Game("C", roles=C, rules=Rules(revival_rate=1), seed=0)
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=4, divinations={4: 2}, guards={6: 3})
        execute(g, 9)
        g.resolve_night(attack=6, guards={6: 3})
        execute(g, 8)
        self.assertEqual(g.alive, {2, 3, 5, 7})
        target, scores = self.choice(g.view(7), Move.REVIVE, C)
        self.assertNotEqual(target, 1)
        self.assertAlmostEqual(scores[1].loss, 1)
        g.resolve_night(attack=3, revive=1)
        self.assertIs(g.outcome.side, Side.WOLVES)

    def test_f1_spy_must_leave_to_win_with_the_wolves(self):
        g = spy_and_fox()
        g.resolve_night(attack=3)
        execute(g, 8)
        self.assertEqual(g.alive, {1, 2, 5, 6, 9})
        target, scores = self.choice(g.view(9), Move.DEPART, SPY)
        self.assertEqual(target, 9)
        self.assertGreater(scores[9].win, scores[None].win)
        g.resolve_night(attack=5, depart=True)
        self.assertEqual(g.outcome.winners, {1, 2, 9})

    def test_f2_spy_waits_to_avoid_a_fox_victory(self):
        g = spy_and_fox()
        self.assertEqual(g.alive, {1, 2, 3, 5, 6, 8, 9})
        target, scores = self.choice(g.view(9), Move.DEPART, SPY)
        self.assertIsNone(target)
        self.assertGreater(scores[None].win, scores[9].win)
        g.resolve_night(attack=3, depart=True)
        self.assertIs(g.outcome.side, Side.FOX)
