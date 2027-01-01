"""Seat-local decisions expose only actions available at the current phase."""

import unittest

from momokuri import Game, Move, Rules, decide
from tests.test_game import A, C, F, execute, swap


class StrategyViewTests(unittest.TestCase):
    def assert_targets(self, view, kind, targets):
        decision = decide(view, samples=2)
        self.assertIs(decision.kind, kind)
        self.assertCountEqual([item.target for item in decision.ranking], targets)

    def test_hidden_spy_attack_and_pending_votes_do_not_affect_decision(self):
        views = []
        for roles, attack, vote in ((F, 3, 6), (swap(F, 3, 9), 9, 7)):
            g = Game("F", roles=roles, seed=1)
            g.resolve_night(divinations={4: 1})
            execute(g, 8)
            # The same two seats go missing, with their causes exchanged.
            g.resolve_night(attack=attack, divinations={4: 2}, guards={6: 7, 7: 6}, depart=True)
            g.vote(1, vote)
            views.append(g.view(5))
        self.assertEqual(*views)
        decision = decide(views[0], seed=7, samples=3)
        self.assertIs(decision.kind, Move.VOTE)
        self.assertEqual(decision, decide(views[0], seed=7, samples=3))
        self.assertEqual(decision, decide(views[1], seed=7, samples=3))

    def test_public_observer_controller_and_invalid_parameters_are_rejected(self):
        g = Game("A", roles=A)
        for view in (g.view(), g, None):
            with self.assertRaises(ValueError):
                decide(view, samples=2)
        for kwargs in ({"samples": 0}, {"samples": True}, {"samples": 1.5}, {"seed": False}):
            with self.assertRaises(ValueError):
                decide(g.view(1), **kwargs)

    def test_no_decision_after_voting_death_or_game_end(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 2})
        self.assert_targets(g.view(3), Move.VOTE, g.alive - {3})
        g.vote(3, 0)  # Seat zero survived, so a vote for zero is a real vote.
        g.open_voting()
        self.assertIsNone(decide(g.view(3), samples=2))
        for voter in sorted(g.alive - {3}):
            g.vote(voter, 1 if voter != 1 else 2)
        self.assertIsNone(decide(g.view(1), samples=2))
        g.resolve_night(attack=0, divinations={4: 2, 5: 2}, guards={6: 5})
        execute(g, 2)
        self.assertIsNotNone(g.outcome)
        self.assertIsNone(decide(g.view(4), samples=2))

    def test_first_victim_acts_and_later_guards_can_protect_each_other(self):
        g = Game("F", roles=swap(F, 0, 4))
        self.assert_targets(g.view(1), Move.ATTACK, {0})
        self.assert_targets(g.view(0), Move.DIVINE, range(1, 10))
        for seat in (6, 7, 9):
            self.assertIsNone(decide(g.view(seat), samples=2))
        g.resolve_night(divinations={0: 1})
        execute(g, 3)
        self.assert_targets(g.view(1), Move.ATTACK, g.alive - {1, 2})
        for seat in (6, 7):
            self.assert_targets(g.view(seat), Move.GUARD, g.alive - {seat})
        self.assert_targets(g.view(9), Move.DEPART, {None, 9})

    def test_revival_skip_depends_on_rules(self):
        for skip in (False, True):
            g = Game("C", roles=C, rules=Rules(allow_skip_revival=skip))
            g.resolve_night(divinations={4: 1})
            execute(g, 1)
            self.assertIsNone(decide(g.view(7), samples=2))
            g.resolve_night(attack=3, guards={6: 4}, divinations={4: 2})
            execute(g, 8)
            targets = {0, 1, 3, 8}
            if skip:
                targets.add(None)
            self.assert_targets(g.view(7), Move.REVIVE, targets)
