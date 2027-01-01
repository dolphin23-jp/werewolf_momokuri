"""A private agreement shapes public suggestions only while the pair is safe."""

import unittest

from momokuri import Claim, Game, Role, Tactic, propose_plan
from momokuri._wolf import agreed_play, safe_to_distance
from tests.test_game import B, F, execute, swap


def opening(play=Tactic.FEUD):
    game = Game("B", roles=swap(B, 0, 3))
    game.whisper(1, "明日の相談", play=play)
    game.whisper(2, "了解")
    game.resolve_night(divinations={4: 3})
    return game


class WolfLineTests(unittest.TestCase):
    def propose(self, game, actor, play):
        plan = propose_plan(game.view(actor))
        partner = 3 - actor
        self.assertEqual((plan.tactic, plan.target, plan.focus), (play, partner, partner))
        self.assertEqual((plan.reason, plan.trust, plan.read), (None, None, None))
        game.nominate(actor, plan.target, plan.text)
        self.assertIsNone(propose_plan(game.view(actor)))
        return game.view().events[-1]

    def test_first_speaker_can_be_either_wolf_only_feud_answers(self):
        for first in (1, 2):
            with self.subTest(first=first):
                other = 3 - first
                one, both = opening(Tactic.DISTANCE), opening(Tactic.FEUD)
                self.propose(one, first, Tactic.DISTANCE)
                self.propose(both, first, Tactic.FEUD)
                self.assertEqual(one.view(4), both.view(4))
                self.assertIsNone(propose_plan(one.view(other)))
                reply = self.propose(both, other, Tactic.FEUD)
                self.assertEqual(reply.nomination, first)
                self.assertFalse(hasattr(reply, "play") or hasattr(reply, "tactic"))

    def test_no_agreement_no_play_and_yesterday_does_not_carry_over(self):
        self.assertIsNone(propose_plan(opening(None).view(1)))
        game = opening()
        execute(game, 6)
        game.resolve_night(attack=7, divinations={4: 3})
        self.assertEqual(len(game.alive), 7)
        for actor in (1, 2):
            self.assertIsNone(agreed_play(game.view(actor)))
            self.assertIsNone(propose_plan(game.view(actor)))

    def test_opening_cites_the_public_report_or_ballot_not_an_unseen_order(self):
        game = opening()
        game.claim(2, Claim(Role.SEER, 1, 8, False))
        self.assertIn("席8", self.propose(game, 1, Tactic.FEUD).text)
        execute(game, 6)
        game.whisper(2, "今日は片方だけ", play=Tactic.DISTANCE)
        game.resolve_night(attack=7, divinations={4: 3})
        self.assertIn("席6", self.propose(game, 1, Tactic.DISTANCE).text)

    def test_no_forced_feud_after_a_different_nomination_or_report(self):
        game = opening()
        game.nominate(2, 3, "席3に投票する。")
        self.assertIsNone(propose_plan(game.view(1)))
        for actor, target, black in ((1, 2, False), (2, 1, False), (2, 3, True)):
            with self.subTest(actor=actor, target=target):
                game = opening()
                game.claim(actor, Claim(Role.SEER, 1, target, black))
                self.assertIsNone(propose_plan(game.view(1)))
        game = opening()
        game.claim(1, Claim(Role.SEER, 1, 2, True))
        self.assertIs(propose_plan(game.view(1)).tactic, Tactic.BUS)

    def test_pressure_can_cancel_the_answer_or_change_it_to_defense_or_sacrifice(self):
        game = opening()
        self.propose(game, 1, Tactic.FEUD)
        game.claim(4, Claim(Role.SEER, 1, 1, True))
        self.assertIs(propose_plan(game.view(2)).tactic, Tactic.DEFEND)
        game.nominate(5, 1, "席1を吊ろう。")
        self.assertIs(propose_plan(game.view(2)).tactic, Tactic.BUS)
        self.assertFalse(safe_to_distance(game.view(1), fox_alive=0))

    def test_fox_risk_and_revotes_matter_for_real_votes(self):
        game = Game("F", roles=F)
        game.whisper(1, "明日の相談", play=Tactic.FEUD)
        game.resolve_night(divinations={4: 3})
        self.assertIsNone(agreed_play(game.view(9)))  # The spy knows both wolves.
        self.propose(game, 2, Tactic.FEUD)
        self.propose(game, 1, Tactic.FEUD)
        game.open_voting()
        self.assertTrue(safe_to_distance(game.view(1), fox_alive=0))
        self.assertFalse(safe_to_distance(game.view(1), fox_alive=0.5))
        for voter in sorted(game.alive):
            game.vote(voter, voter % 9 + 1)
        self.assertEqual(game.round, 2)
        self.assertFalse(safe_to_distance(game.view(1), fox_alive=0))

    def test_fresh_agreement_cannot_override_a_small_board(self):
        game = opening(None)
        execute(game, 6)
        game.resolve_night(attack=7, divinations={4: 3})
        execute(game, 5)
        game.whisper(2, "明日の相談", play=Tactic.FEUD)
        game.resolve_night(attack=8, divinations={4: 3})
        self.assertEqual(len(game.alive), 5)
        self.assertIsNone(propose_plan(game.view(1)))
