"""Check fox endgames and speaker credibility without revealing hidden cards to voters."""

from random import Random
import unittest

from examples.fox import position
from examples.strategy import decision_log
from momokuri import (
    Claim, Evidence, Game, Preference, Role as R, decide, infer, propose_nomination,
)
from momokuri._forecast import Signals
from momokuri._tactics import FoxPlan, fox_plan
from momokuri.strategy import _rank
from tests.test_game import A, B, C, execute, swap


class ExecutionRiskTests(unittest.TestCase):
    def test_no_fox_or_dead_fox_means_no_fox_risk(self):
        b = Game("B", roles=B)
        b.resolve_night(divinations={4: 1})
        c = Game("C", roles=C)
        c.resolve_night(divinations={4: 8})
        for game in (b, c):
            belief = infer(game.view())
            risks = belief.execution_risks()
            self.assertEqual(set(risks), game.alive)
            self.assertFalse(any(r.fox_win for r in risks.values()))
            self.assertIsNone(fox_plan(belief))

    def test_last_wolf_and_parity_are_separate_paths_to_fox_win(self):
        # Known fox at 0. Six alive and two known wolves, so removing
        # any human ends the game for the fox, removing a wolf does not.
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 2})
        execute(g, 7)
        g.resolve_night(attack=4, divinations={4: 1, 5: 2}, guards={6: 5})
        execute(g, 8)
        g.resolve_night(attack=5, divinations={5: 2}, guards={6: 3})
        self.assertEqual(g.alive, {0, 1, 2, 3, 6, 9})
        p = infer(g.view(1))
        risks = p.execution_risks()
        for i in g.alive:
            self.assertAlmostEqual(risks[i].last_wolf, 0)
            self.assertAlmostEqual(risks[i].parity, float(i in (3, 6, 9)))
        execute(g, 1)
        g.resolve_night(attack=3, guards={6: 9})
        p = infer(g.view(2))
        risks = p.execution_risks()
        self.assertAlmostEqual(risks[0].fox_win, 0)
        self.assertAlmostEqual(risks[2].last_wolf, 1)
        self.assertAlmostEqual(risks[2].parity, 0)
        for i in (6, 9):
            self.assertAlmostEqual(risks[i].fox_win, 1)
            self.assertAlmostEqual(risks[i].parity, 1)
        self.assertEqual(fox_plan(p, voter=2), FoxPlan(2, 0))

    def test_joint_probability_cannot_be_replaced_by_marginal_product(self):
        # Five living seats preclude two wolves plus a fox. Any live fox
        # here coexists with exactly one wolf, despite both being uncertain.
        g = Game("A", roles=swap(A, 0, 8))
        g.resolve_night(divinations={4: 1, 5: 7})
        execute(g, 1)
        g.resolve_night(attack=4, divinations={4: 2, 5: 3}, guards={6: 5})
        execute(g, 7)
        g.resolve_night(attack=5, divinations={5: 2}, guards={6: 3})
        p = infer(g.view())
        one, fox = p.living_counts(R.WOLF)[1], p.living_counts(R.FOX)[1]
        self.assertLess(one, 1)
        self.assertGreater(fox, 0)
        self.assertAlmostEqual(sum(r.last_wolf for r in p.execution_risks().values()), fox)
        self.assertGreater(fox, one * fox)
        # A bat has no duty to prevent a fox win, even with a strong prior.
        hint = Evidence("one hypothesis", dict(enumerate(g.roles)), 50)
        self.assertIsNone(decide(g.view(9), evidence=[hint], samples=2).plan)

    def test_old_seed_32_villagers_hold_wolf_and_hunt_fox(self):
        game = position()
        for i in (1, 2, 9):
            view = game.view(i)
            self.assertIsNone(view.own_vote)
            advice = propose_nomination(view)
            self.assertEqual(advice[0], 7)
            self.assertIn("席8", advice[1])
            choice = decide(view, samples=64, seed=0)
            self.assertEqual(choice.plan, FoxPlan(8, 7))
            self.assertEqual(choice.target, 7)
            self.assertGreater(dict(choice.risks)[8].last_wolf, 0.4)
            self.assertTrue(any("即狐勝ち" in s for s in decision_log(view, choice)))
        self.assertIsNone(decide(game.view(7), samples=2).plan)
        self.assertIsNone(game.outcome)

    def test_close_win_estimates_can_favor_fox_plan_but_not_a_clear_loss(self):
        win, draw, lose = Preference.WIN, Preference.DRAW, Preference.LOSS
        plan = FoxPlan(1, 2)
        scores = {1: [win, lose, win, draw], 2: [lose, win, win, lose]}
        ranking, reason = _rank(scores, {1: 2, 2: 1}, Random(2), plan=plan)
        self.assertEqual((ranking[0].target, reason), (2, "fox_risk"))
        scores[2] = [lose] * 4
        ranking, reason = _rank(scores, {1: 1, 2: 2}, Random(2), plan=plan)
        self.assertEqual((ranking[0].target, reason), (1, "win"))


class CredibilityTests(unittest.TestCase):
    def test_contradictory_seer_has_zero_credibility_without_eliminating_card(self):
        g = Game("A", roles=swap(A, 0, 8))
        g.resolve_night(divinations={4: 3, 5: 8})
        g.claim(5, Claim(R.SEER, 1, 3, False))
        public = infer(g.view())
        seer = infer(g.view(4))
        self.assertGreater(public.credibility()[5], 0)
        self.assertEqual(seer.credibility()[5], 0)
        self.assertTrue(seer.allows({5: R.SEER}))
        self.assertNotIn(5, infer(g.view(5)).credibility())
        self.assertFalse(infer(g.view(), use_claims=False).credibility())
        self.assertEqual(Signals.from_view(g.view(4)), Signals.from_view(g.view()))
        g.claim(5, Claim(R.SEER, 1, 1, True))
        self.assertEqual(infer(g.view()).credibility()[5], 0)
        signals = Signals.from_view(g.view())
        self.assertNotIn(5, signals.likely_targets)
        self.assertNotIn(1, signals.credible_black)
        g.claim(5, Claim(R.SEER, retract=True))
        self.assertFalse(infer(g.view()).credibility())

    def test_early_white_increases_the_cover_hypothesis_only_once(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        white = Claim(R.SEER, 1, 2, False)
        g.claim(1, white)
        heard = infer(g.view(7))
        # Given a wolf speaker, two otherwise symmetric possible partners
        # now differ only by the explicit early white on seat 2.
        self.assertAlmostEqual(heard.probability({1: R.WOLF, 2: R.WOLF}),
                               2 * heard.probability({1: R.WOLF, 8: R.WOLF}))
        g.claim(1, white)
        self.assertEqual(heard, infer(g.view(7)))

    def test_two_true_seers_are_possible_even_when_both_report_black(self):
        g = Game("A", roles=swap(A, 0, 8))
        g.resolve_night(divinations={4: 1, 5: 2})
        g.claim(4, Claim(R.SEER, 1, 1, True))
        g.claim(5, Claim(R.SEER, 1, 2, True))
        belief = infer(g.view(3))
        self.assertGreater(belief.probability({4: R.SEER, 5: R.SEER}), 0)
        self.assertGreater(belief.probability({4: R.WOLF, 5: R.WOLF}), 0)
        self.assertAlmostEqual(belief.credibility()[4], belief.credibility()[5])

    def test_claiming_black_on_a_partner_remains_possible(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        g.claim(1, Claim(R.SEER, 1, 2, True))
        self.assertEqual(propose_nomination(g.view(1))[0], 2)
        pair = {1: R.WOLF, 2: R.WOLF}
        p = infer(g.view(3))
        self.assertGreater(p.probability(pair), 0)
        g.claim(2, Claim(R.SEER, 1, 1, False))
        p = infer(g.view(3))
        self.assertTrue(p.allows(pair))
        self.assertGreater(p.probability(pair), 0)
        self.assertEqual(Signals.from_view(g.view(1)), Signals.from_view(g.view(4)))
