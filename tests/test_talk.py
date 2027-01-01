"""Exercise the claim loop with genuine snapshots and public announcements."""

import unittest

from momokuri import Claim, Game, Role as R, Rules
from momokuri.talk import propose_claim
from tests.test_game import A, B, C, F, execute, swap


class TalkTests(unittest.TestCase):
    def post(self, game, seat, seed=0):
        claim = propose_claim(game.view(seat), seed=seed)
        self.assertIsNotNone(claim)
        game.claim(seat, claim)
        return claim

    def test_b_concealed_white_and_backlog(self):
        g = Game("B", roles=B)
        self.assertIsNone(propose_claim(g.view(4)))
        g.resolve_night(divinations={4: 7})
        self.assertIsNone(propose_claim(g.view(4)))
        self.assertIsNone(propose_claim(g.view(9)))  # Dead slave.
        self.assertEqual(self.post(g, 0), Claim(R.NOBLE))
        execute(g, 1)
        g.resolve_night(attack=6, divinations={4: 2})
        self.assertEqual(self.post(g, 4), Claim(R.SEER, 1, 7, False))
        self.assertEqual(self.post(g, 4), Claim(R.SEER, 2, 2, True))
        self.assertIsNone(propose_claim(g.view(4)))
        self.assertEqual(self.post(g, 5), Claim(R.MEDIUM, 2, 1, True))

    def test_b_black_counterclaim_and_public_pressure_break_concealment(self):
        for reason in ("black", "rival", "pressure"):
            g = Game("B", roles=B)
            target = 1 if reason == "black" else 7
            g.resolve_night(divinations={4: target})
            if reason == "rival":
                g.claim(6, Claim(R.SEER, 1, 3, False))
            if reason == "pressure":
                g.nominate(2, 7, "席7")
                g.nominate(3, 7, "席7")
            self.assertEqual(self.post(g, 4), Claim(R.SEER, 1, target, reason == "black"))

    def test_guard_and_revival_reports_only_describe_attempts(self):
        g = Game("C", roles=C, rules=Rules(first_revival_rate=1))
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=3, guards={6: 3}, divinations={4: 2})
        g.claim(2, Claim(R.SEER, 2, 6, True))
        self.assertEqual(self.post(g, 6), Claim(R.HUNTER, 2, 3))
        execute(g, 8)
        g.resolve_night(attack=5, guards={6: 7}, divinations={4: 2}, revive=0)
        self.assertEqual(self.post(g, 7), Claim(R.MAGICIAN, 3, 0))
        self.assertEqual(self.post(g, 6), Claim(R.HUNTER, 3, 7))
        self.assertIsNone(propose_claim(g.view(7)))

    def test_wolf_assignment_and_forced_curse_target(self):
        g = Game("C", roles=C)
        g.whisper(1, "占い役の相談", fake_seer=2)
        g.whisper(2, "了解")
        g.resolve_night(divinations={4: 8})
        self.assertIsNone(propose_claim(g.view(1)))
        # Only a divination of seat 8 explains the extra death in C.
        self.assertEqual(self.post(g, 2), Claim(R.SEER, 1, 8, False))
        self.assertIsNone(propose_claim(g.view(2)))
        execute(g, 3)
        g.resolve_night(attack=5, guards={6: 4}, divinations={4: 1})
        report = self.post(g, 2)
        self.assertEqual((report.role, report.night), (R.SEER, 2))
        self.assertNotIn(report.target, {0, 2, 3, 8})
        g.claim(2, Claim(R.SEER, retract=True))
        self.assertIsNone(propose_claim(g.view(2)))

    def test_wolves_can_stay_hidden_or_choose_one_bluffer_without_a_plan(self):
        for hide in (False, True):
            g = Game("A", roles=A)
            if hide:
                g.whisper(1, "潜伏")
            g.resolve_night(divinations={4: 1, 5: 2})
            proposals = [propose_claim(g.view(i)) for i in (1, 2)]
            self.assertEqual(sum(c is not None for c in proposals), 0 if hide else 1)
            self.assertIsNone(propose_claim(g.view(0)))  # Publicly identified fox.
            g.claim(7, Claim(R.BAT))
            self.assertEqual(self.post(g, 9), Claim(R.BAT))

    def test_medium_bluff_follows_execution_and_triggers_a_counterclaim(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        self.assertEqual(self.post(g, 6, seed=6), Claim(R.MEDIUM))
        self.assertEqual(self.post(g, 5), Claim(R.MEDIUM))
        execute(g, 1)
        g.resolve_night(attack=8, divinations={4: 2})
        report = self.post(g, 6, seed=6)
        self.assertEqual((report.role, report.night, report.target), (R.MEDIUM, 2, 1))
        self.assertIsNone(propose_claim(g.view(6), seed=6))

    def test_returning_bluffer_does_not_invent_orders_while_dead(self):
        g = Game("C", roles=swap(C, 0, 9), rules=Rules(first_revival_rate=1))
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=3, guards={6: 4}, divinations={4: 2})
        execute(g, 8)
        g.resolve_night(attack=5, guards={6: 7}, divinations={4: 2}, revive=0)
        g.claim(0, Claim(R.SEER))
        self.assertEqual(self.post(g, 0).night, 1)
        self.assertIsNone(propose_claim(g.view(0)))

    def test_spy_and_fox_mix_silence_and_bluffs_across_seeds(self):
        for variant, roles, actor in (("F", F, 9), ("C", C, 8)):
            g = Game(variant, roles=roles)
            g.resolve_night(divinations={4: 1})
            view = g.view(actor)
            claims = {propose_claim(view, seed=i) for i in range(12)}
            self.assertIn(None, claims)
            self.assertEqual({c.role for c in claims if c}, {R.SEER, R.MEDIUM})
            g.open_voting()
            self.assertIsNone(propose_claim(g.view(actor)))
