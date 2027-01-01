import unittest

from momokuri import Ballot, Game, Phase, Role, Side, Silence, Speech


ROLES = (
    Role.VILLAGER, Role.WOLF, Role.WOLF, Role.SEER, Role.MEDIUM,
    Role.HUNTER, Role.FOX, Role.MAGICIAN, Role.MADMAN, Role.VILLAGER,
)
# Seats 0 and 6 die on the first night, leaving eight voters.
TIE = ((1, 2), (2, 1), (3, 2), (4, 1), (5, 2), (7, 1), (8, 2), (9, 1))


class DayTests(unittest.TestCase):
    def setUp(self):
        self.game = Game("C", roles=ROLES, seed=0)
        self.game.resolve_night(divinations={3: 6})

    def assert_rejected(self, action, *args, **kwargs):
        def snapshots():
            return tuple(self.game.view(i) for i in range(10))

        before = snapshots()
        with self.assertRaises(ValueError):
            action(*args, **kwargs)
        self.assertEqual(snapshots(), before)

    def test_private_early_vote_and_full_revote(self):
        g = self.game
        public, other = g.view(), g.view(2)
        g.vote(1, 2)
        self.assertEqual(g.view(1).own_vote, 2)
        self.assertEqual((g.view(), g.view(2)), (public, other))
        g.open_voting()
        for voter, target in TIE[1:-1]:
            g.vote(voter, target)
        self.assertEqual(g.view().events, public.events)
        self.assertEqual(g.view(1).own_vote, 2)
        g.vote(*TIE[-1])
        self.assertEqual(g.view().events[-1], Ballot(2, 1, TIE, None))
        self.assertIsNone(g.view(1).own_vote)
        self.assertEqual((g.phase, g.round), (Phase.VOTING, 2))

        # Neither leader from round one wins the second vote.
        for voter in sorted(g.alive):
            g.vote(voter, 3 if voter != 3 else 1)
        self.assertEqual(g.view().events[-1].executed, 3)
        self.assertNotIn(3, g.alive)
        self.assertIs(g.phase, Phase.NIGHT)
        self.assert_rejected(g.vote, 1, 2)

    def test_draw_only_on_fourth_tie_and_no_further_actions(self):
        g = self.game
        for number in range(1, 5):
            self.assertIsNone(g.outcome)
            for pair in TIE:
                g.vote(*pair)
            self.assertEqual(g.view().events[-1], Ballot(2, number, TIE, None))
        self.assertIs(g.phase, Phase.ENDED)
        self.assertIs(g.outcome.side, Side.DRAW)
        self.assert_rejected(g.vote, 1, 2)
        self.assert_rejected(g.open_voting)
        self.assert_rejected(g.silence, 1)
        self.assert_rejected(g.speak, 1, "続けよう")
        self.assert_rejected(g.whisper, 1, "相談")
        self.assert_rejected(g.resolve_night, attack=4, divinations={3: 1}, guards={5: 1})

    def test_invalid_votes_and_phase_boundaries(self):
        g = self.game
        g.vote(2, 1)
        for pair in ((2, 3), (1, 1), (6, 2), (1, 0), (1, 10), (True, 2), (3, True)):
            self.assert_rejected(g.vote, *pair)
        g.open_voting()
        self.assert_rejected(g.open_voting)
        self.assert_rejected(g.speak, 1, "待って")
        self.assert_rejected(g.silence, 1)

    def test_speech_cost_rounds_up_and_stops_at_zero(self):
        g = self.game
        self.assertEqual(g.minutes, 720)
        self.assert_rejected(g.speak, 1, "   ")
        self.assert_rejected(g.speak, 6, "発言")
        for length, cost in ((20, 15), (21, 30), (41, 45)):
            text = "あ" * length
            g.speak(1, f" {text} ")
            self.assertEqual(g.view().events[-1], Speech(2, 1, text, cost))
        for _ in range(10):
            g.speak(2, "い" * 100)
        self.assertEqual(g.minutes, 30)
        g.speak(2, "う" * 61)
        self.assertEqual(g.view().events[-1].minutes, 30)
        self.assertEqual((g.phase, g.minutes), (Phase.VOTING, 0))

    def test_silence_requires_fresh_strict_majority_each_time(self):
        g = self.game
        self.assert_rejected(g.silence, 0)
        for remaining in range(720, 0, -120):
            public = g.view()
            for voter in range(1, 5):
                g.silence(voter)
            self.assertEqual(g.view(), public)
            self.assertTrue(g.view(1).requested_silence)
            self.assertFalse(g.view(5).requested_silence)
            self.assert_rejected(g.silence, 1)
            self.assertEqual(g.minutes, remaining)
            g.silence(5)
            self.assertFalse(g.view(1).requested_silence)
            self.assertEqual(g.view().events[-1], Silence(2))
            self.assertEqual(g.minutes, remaining - 120)
        self.assertIs(g.phase, Phase.VOTING)
