"""Test observable inferences and probabilities, not just the true role cards."""

import unittest
from dataclasses import replace
from random import Random

from momokuri import (
    Ability, Action, Contradiction, Dawn, Evidence, Game, Role as R, Rules, infer,
)
from tests.test_game import A, B, C, F, execute, swap


class FactsTests(unittest.TestCase):
    def test_combinations_are_not_independent(self):
        result = infer(Game("A").view())
        self.assertEqual(result.count, 362880)
        self.assertEqual(result.probability({0: R.WOLF}), 0)
        self.assertAlmostEqual(result.probability({1: R.WOLF}), 2 / 9)
        self.assertAlmostEqual(result.probability({1: R.WOLF, 2: R.WOLF}), 1 / 36)
        self.assertAlmostEqual(result.probability({0: R.SEER}), 2 / 8)
        self.assertFalse(result.allows({1: R.WOLF, 2: R.WOLF, 3: R.WOLF}))
        self.assertEqual(set(result.living_counts(R.WOLF)), {2})

    def test_initial_fox_and_curse_are_distinct(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 2})
        self.assertEqual(infer(g.view()).possible_roles(0), {R.FOX})
        other = Game("A", roles=A)
        other.resolve_night(divinations={4: 0, 5: 2})
        public = infer(other.view())
        self.assertTrue(public.allows({0: R.FOX}))
        self.assertTrue(public.allows({0: R.VILLAGER}))
        self.assertEqual(infer(other.view(4)).possible_roles(0), public.possible_roles(0))

    def test_initial_noble_and_substitute_become_public(self):
        g = Game("B", roles=B)
        self.assertGreater(len(infer(g.view(0)).possible_roles(9)), 1)
        self.assertEqual(infer(g.view(9)).possible_roles(0), {R.NOBLE})
        g.resolve_night(divinations={4: 7})
        result = infer(g.view())
        self.assertEqual(result.possible_roles(0), {R.NOBLE})
        self.assertEqual(result.possible_roles(9), {R.SLAVE})
        self.assertEqual(result.deductions[-1].after, result.count)

    def test_later_substitution_is_not_publicly_certain(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        execute(g, 8)
        g.resolve_night(attack=3, divinations={4: 7})
        wolves = infer(g.view(2))
        self.assertTrue(infer(g.view()).allows({9: R.VILLAGER}))
        self.assertEqual(wolves.possible_roles(3), {R.NOBLE})
        self.assertEqual(wolves.possible_roles(9), {R.SLAVE})

    def test_private_readings_and_surviving_white(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        result = infer(g.view(4))
        self.assertNotIn(R.FOX, result.possible_roles(3))
        self.assertNotIn(R.WOLF, result.possible_roles(3))
        self.assertTrue(infer(g.view()).allows({3: R.FOX}))
        execute(g, 1)
        g.resolve_night(attack=3, guards={6: 4}, divinations={4: 2})
        self.assertEqual(infer(g.view(4)).possible_roles(2), {R.WOLF})
        medium = infer(g.view(5))
        self.assertEqual(medium.possible_roles(1), {R.WOLF})
        self.assertEqual(set(medium.living_counts(R.WOLF)), {1})
        self.assertTrue(infer(g.view()).allows({1: R.VILLAGER}))

    def test_earlier_vote_cannot_have_ended_the_game(self):
        g = Game("B", roles=B)
        g.resolve_night(divinations={4: 8})
        execute(g, 1)
        g.resolve_night(attack=0, divinations={4: 2})
        execute(g, 7)
        result = infer(g.view())
        self.assertFalse(result.allows({1: R.WOLF, 7: R.WOLF}))
        self.assertEqual(set(result.living_counts(R.WOLF)), {1, 2})
        g.resolve_night(attack=8, divinations={4: 2})
        execute(g, 2)
        self.assertEqual(infer(g.view()).count, 1)

    def test_revival_requires_a_magician_alive_at_dusk(self):
        g = Game("C", roles=C, rules=Rules(revival_rate=1))
        g.resolve_night(divinations={4: 3})
        execute(g, 1)
        g.resolve_night(attack=3, divinations={4: 2}, guards={6: 2})
        execute(g, 8)
        g.resolve_night(attack=7, divinations={4: 6}, guards={6: 4}, revive=1)
        before = infer(g.view())
        self.assertTrue(before.allows({7: R.MAGICIAN, 1: R.WOLF}))
        for dead in (0, 1, 3, 8):
            self.assertFalse(before.allows({dead: R.MAGICIAN}))
        impossible = replace(g.view(), rules=Rules(revival_rate=0))
        with self.assertRaises(Contradiction):
            infer(impossible)

    def test_three_missing_implies_a_spy_but_not_which_seat(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 1})
        execute(g, 5)
        g.resolve_night(attack=4, divinations={4: 8}, guards={6: 7, 7: 6}, depart=True)
        result = infer(g.view())
        self.assertTrue(result.allows({9: R.SPY, 8: R.FOX, 4: R.SEER}))
        self.assertTrue(result.allows({8: R.SPY, 4: R.FOX, 9: R.SEER}))
        self.assertNotIn(R.SPY, result.possible_roles(3))
        self.assertFalse(any(result.allows({i: R.MADMAN}) for i in range(10)))
        wolf = infer(g.view(1))
        self.assertTrue(wolf.allows({4: R.SEER}))
        self.assertTrue(wolf.allows({4: R.VILLAGER, 3: R.SEER}))
        self.assertEqual(wolf.possible_roles(8), {R.SPY, R.FOX})

    def test_inconsistent_observations_do_not_fall_back_to_truth(self):
        v = Game("A", roles=A).view(4)
        with self.assertRaises(Contradiction):
            infer(replace(v, known_roles=((0, R.WOLF),)))
        with self.assertRaises(Contradiction):
            infer(replace(v, events=(Dawn(2, (), None),),
                          private=(Action(1, Ability.DIVINE, 0, False),)))
        with self.assertRaises(TypeError):
            infer(Game("A"))


class WeightTests(unittest.TestCase):
    def test_f_prior_and_private_overrides(self):
        g = Game("F", rules=Rules(spy_rate=0.25), requested=R.SPY)
        result = infer(g.view())
        self.assertAlmostEqual(result.living_counts(R.SPY)[1], 0.25)
        self.assertAlmostEqual(result.probability({0: R.SPY}), 0.25 / 8)
        self.assertAlmostEqual(infer(g.view(1)).living_counts(R.SPY)[1], 1)
        forced = Game("F", rules=Rules(spy_rate=0), requested=R.SPY)
        public = infer(forced.view())
        self.assertTrue(public.allows({1: R.SPY}))
        self.assertEqual(public.probability({1: R.SPY}), 0)
        self.assertAlmostEqual(infer(forced.view(1)).probability({1: R.SPY}), 1)

    def test_claims_are_soft_and_a_quote_is_not_another_source(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 3})
        original = infer(g.view())
        g.speak(1, "占いCO")
        g.speak(4, "1が占いCOしたね")
        self.assertEqual(infer(g.view()), original)
        hint = Evidence("2/1/claim", {1: R.SEER}, 1)
        updated = infer(g.view(), evidence=[hint, hint])
        self.assertEqual(original.count, updated.count)
        p = original.probability({1: R.SEER})
        self.assertAlmostEqual(updated.probability({1: R.SEER}), 2*p/(1+p))
        self.assertTrue(updated.allows({1: R.WOLF}))
        self.assertEqual(infer(g.view(4), evidence=[hint]).probability({1: R.SEER}), 0)
        with self.assertRaises(ValueError):
            infer(g.view(), evidence=[hint, replace(hint, points=-1)])

    def test_extreme_evidence_is_rejected_before_allocating_score_groups(self):
        with self.assertRaises(ValueError):
            infer(Game("C").view(), evidence=[Evidence("vote", {1: R.WOLF}, 10**9)])

    def test_sampling_preserves_joint_constraints_and_is_repeatable(self):
        g = Game("F", roles=F)
        result = infer(g.view(9), evidence=[Evidence("vote", {0: R.HUNTER}, -1)])
        left, right = Random(7), Random(7)
        samples = [result.sample(left) for _ in range(12)]
        self.assertEqual(samples, [result.sample(right) for _ in range(12)])
        self.assertGreater(len(set(samples)), 1)
        for roles in samples:
            self.assertTrue(result.allows(dict(enumerate(roles))))
            self.assertEqual(roles.count(R.WOLF), 2)
            self.assertIs(roles[9], R.SPY)
