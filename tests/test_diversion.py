"""Public grounds for a distraction, selected with the speaker's own information."""

import unittest

from momokuri import Claim, Evidence, Game, Role as R, infer, vote_reasons
from momokuri._diversion import diversion
from momokuri._plan import Tactic
from tests.test_game import B, C, F, execute, swap


def opening(variant):
    game = Game(variant, roles={"B": swap(B, 0, 3), "C": C, "F": F}[variant])
    game.resolve_night(divinations={4: 1})
    return game


def plan(game, seat, eligible=None, evidence=()):
    view = game.view(seat)
    choices = view.alive if eligible is None else frozenset(eligible)
    return diversion(view, infer(view, evidence=evidence), choices)


class DiversionTests(unittest.TestCase):
    def test_madman_exploits_opposing_readings_without_endorsing_a_rival(self):
        g = opening("B")
        self.assertIsNone(plan(g, 6))
        g.claim(4, Claim(R.SEER, 1, 1, True))
        g.claim(5, Claim(R.SEER, 1, 1, False))
        suggestion = plan(g, 6)
        self.assertIs(suggestion.tactic, Tactic.SPLIT)
        self.assertEqual((suggestion.target, suggestion.focus), (4, 5))
        self.assertIn("席1", suggestion.text)
        g.claim(6, Claim(R.SEER))
        counter = plan(g, 6)
        self.assertEqual(counter.target, 4)
        self.assertIsNone(counter.trust)
        self.assertNotIn("席5", counter.text)
        g.claim(6, Claim(R.SEER, 1, 4, False))
        self.assertIsNone(plan(g, 6))

    def test_spy_preserves_known_wolves_and_does_not_disclose_the_pack(self):
        g = opening("F")
        g.claim(1, Claim(R.SEER, 1, 4, True))
        self.assertIsNone(plan(g, 9))
        g.claim(4, Claim(R.SEER, 1, 1, True))
        self.assertIsNone(plan(g, 9, {1, 2}))
        suggestion = plan(g, 9)
        self.assertEqual((suggestion.tactic, suggestion.target), (Tactic.SPLIT, 4))
        for secret in ("席2", "スパイ", "仲間"):
            self.assertNotIn(secret, suggestion.text)
        g.nominate(9, suggestion.target, suggestion.text)
        self.assertIsNone(plan(g, 9))

    def test_no_echo_or_pile_on_and_no_retracted_claim(self):
        g = opening("F")
        g.claim(4, Claim(R.SEER, 1, 1, True))
        suggestion = plan(g, 9)
        g.claim(4, Claim(R.SEER, retract=True))
        self.assertIsNone(plan(g, 9))
        g.claim(4, Claim(R.SEER, 1, 1, True))
        g.speak(3, "私もそう思う。" + suggestion.text)
        self.assertIsNone(plan(g, 9))
        g.claim(4, Claim(R.SEER, retract=True))
        g.nominate(4, 1, "席1を吊りたい")
        self.assertIsNotNone(plan(g, 9))
        g.nominate(5, 4, "席4が気になる")
        g.nominate(6, 4, "席4を疑う")
        self.assertIsNone(plan(g, 9, {4}))

    def test_only_two_ballot_challenges_per_day(self):
        g = opening("B")
        for speaker in (3, 4, 5):
            g.nominate(speaker, 1, "席1に投票したい")
        execute(g, 8)
        g.resolve_night(attack=7, divinations={4: 2})
        reasons = {r.actor: r for r in vote_reasons(g.view().events)}
        self.assertEqual(plan(g, 6, {3}).reason, reasons[3])
        g.challenge(1, reasons[4])
        g.challenge(2, reasons[5])
        self.assertIsNone(plan(g, 6, {3}))

    def test_fox_waits_for_pressure_and_uses_an_actual_nomination(self):
        g = opening("C")
        hint = (Evidence("likely wolf", {1: R.WOLF}, 12),)
        g.nominate(4, 1, "席1が怪しい")
        self.assertIsNone(plan(g, 8, evidence=hint))
        g.nominate(5, 8, "席8も疑っている")
        suggestion = plan(g, 8, evidence=hint)
        self.assertIs(suggestion.tactic, Tactic.DECOY)
        self.assertEqual((suggestion.target, suggestion.focus), (4, 1))
        self.assertNotIn("狐", suggestion.text)
        self.assertIsNone(plan(g, 3, evidence=hint))

    def test_fox_does_not_defend_the_last_wolf_against_a_seer(self):
        g = opening("C")
        g.claim(4, Claim(R.SEER, 1, 1, True))
        self.assertEqual(plan(g, 8).target, 4)
        execute(g, 1)
        g.resolve_night(attack=7, divinations={4: 2}, guards={6: 4})
        g.claim(4, Claim(R.SEER, 2, 2, True))
        execute(g, 9)
        g.resolve_night(attack=5, divinations={4: 3}, guards={6: 4})
        self.assertGreater(infer(g.view(8)).execution_risks()[2].last_wolf, 0.5)
        self.assertIsNone(plan(g, 8))

    def test_fox_can_deflect_onto_a_seer_when_parity_wins_now(self):
        g = opening("C")
        execute(g, 9)
        g.resolve_night(attack=7, divinations={4: 2}, guards={6: 7})
        execute(g, 3)
        g.resolve_night(attack=5, divinations={4: 2}, guards={6: 4})
        g.claim(4, Claim(R.SEER, 3, 2, True))
        hint = (Evidence("two wolves", {1: R.WOLF, 2: R.WOLF}, 30),)
        self.assertEqual(plan(g, 8, evidence=hint).target, 4)
        execute(g, 4)
        self.assertEqual(g.outcome.winners, {8})
