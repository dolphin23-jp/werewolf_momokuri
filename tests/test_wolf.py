"""Wolf seer stories use public pressure and the speaker's private perspective."""

import unittest

from momokuri import Claim, Game, Role as R
from momokuri._wolf import accused_partner
from momokuri.talk import propose_claim
from tests.test_game import A, B, C, F, execute, swap


def opening():
    g = Game("B", roles=swap(B, 0, 3))
    g.whisper(1, "私が占いを騙る", fake_seer=1)
    g.resolve_night(divinations={4: 2})
    return g


class WolfClaimTests(unittest.TestCase):
    def test_neutral_opening_varies_but_hidden_votes_cannot_push_a_sacrifice(self):
        g = opening()
        view = g.view(1)
        for voter in (3, 4, 5):
            g.vote(voter, 2)
        self.assertEqual(view, g.view(1))
        offers = {propose_claim(view, seed=i) for i in range(20)}
        self.assertIn(Claim(R.SEER, 1, 2, False), offers)
        self.assertNotIn(Claim(R.SEER, 1, 2, True), offers)
        self.assertTrue(any(c.target != 2 for c in offers))

    def test_one_accuser_invites_cover_independent_pressure_invites_sacrifice(self):
        g = opening()
        g.claim(4, Claim(R.SEER, 1, 2, True))
        g.nominate(4, 2, "席2を吊ろう")
        g.nominate(4, 2, "やはり席2")
        self.assertEqual(propose_claim(g.view(1)), Claim(R.SEER, 1, 2, False))
        g.nominate(7, 2, "賛成")
        report = propose_claim(g.view(1))
        self.assertEqual(report, Claim(R.SEER, 1, 2, True))
        g.claim(1, report)
        self.assertEqual(accused_partner(g.view(1)), 2)
        self.assertIsNone(accused_partner(g.view(2)))
        self.assertIsNone(accused_partner(g.view()))
        g.claim(1, Claim(R.SEER, retract=True))
        self.assertIsNone(accused_partner(g.view(1)))

    def test_published_ballot_matters_but_cannot_reverse_a_prior_white(self):
        for first_white in (2, 7):
            g = opening()
            g.claim(1, Claim(R.SEER, 1, first_white, False))
            for voter in sorted(g.alive):
                g.vote(voter, 2 if voter in (3, 4, 5) else 1 if voter == 9 else 9)
            g.resolve_night(attack=6, divinations={4: 1})
            report = propose_claim(g.view(1))
            if first_white == 2:
                self.assertNotEqual(report.target, 2)
            else:
                self.assertEqual(report, Claim(R.SEER, 2, 2, True))
                g.claim(1, report)
                execute(g, 2)
                self.assertIsNone(accused_partner(g.view(1)))

    def test_living_fox_and_forced_curse_both_override_pressure(self):
        for variant, roles, orders in (("A", A, {4: 2, 5: 1}), ("C", C, {4: 8})):
            g = Game(variant, roles=roles)
            g.whisper(1, "占いを騙る", fake_seer=1)
            g.resolve_night(divinations=orders)
            for voter in (3, 4, 5):
                g.nominate(voter, 2, "席2を吊る")
            report = propose_claim(g.view(1))
            self.assertIsNotNone(report)
            self.assertNotEqual(report, Claim(R.SEER, 1, 2, True))
            if variant == "C":
                self.assertEqual(report, Claim(R.SEER, 1, 8, False))

    def test_keep_both_votes_one_execution_away_from_parity(self):
        g = opening()
        g.claim(1, Claim(R.SEER, 1, 6, False))
        execute(g, 6)
        g.resolve_night(attack=8, divinations={4: 3})
        g.claim(1, Claim(R.SEER, 2, 7, False))
        execute(g, 5)
        g.resolve_night(attack=7, divinations={4: 2})
        self.assertEqual(g.alive, {1, 2, 3, 4, 9})
        for voter in (3, 4, 9):
            g.nominate(voter, 2, "席2を吊る")
        self.assertNotEqual(propose_claim(g.view(1)).target, 2)

    def test_spy_cannot_access_a_wolfs_commitment_as_its_own(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 1})
        g.claim(9, Claim(R.SEER, 1, 2, True))
        self.assertIsNone(accused_partner(g.view(9)))
