"""Only a published ballot can turn a prior statement into voting evidence."""

import unittest

from momokuri import Claim, Game, ReasonKind as K, Role, VoteReason, vote_reasons
from tests.test_game import A, C, execute


def morning():
    game = Game("C", roles=C)
    game.resolve_night(divinations={4: 3})
    return game


def ballot(game, targets):
    """Seat 0 is gone. Vote in seat order on day two."""
    for seat, target in enumerate(targets, start=1):
        game.vote(seat, target)


def reasons(game, kind):
    return [r for r in vote_reasons(game.view().events) if r.kind is kind]


class VoteHistoryTests(unittest.TestCase):
    def test_latest_public_nomination_and_only_after_the_ballot_is_complete(self):
        g = morning()
        g.nominate(4, 1, "席1を疑う。")
        g.nominate(4, 2, "やっぱり席2にする。")
        g.nominate(6, 2, "席2かな。")
        g.nominate(6, 1, "席1に変える。")
        g.speak(6, "席4は席2を疑っていたね。")
        g.vote(4, 1)
        self.assertEqual(g.view(4).own_vote, 1)
        for voter in sorted(g.alive - {4, 9}):
            g.vote(voter, 1 if voter != 1 else 2)
        for seat in (None, 4, 6):
            self.assertEqual(vote_reasons(g.view(seat).events), ())
        g.vote(9, 1)
        self.assertEqual(reasons(g, K.MISMATCH), [VoteReason(K.MISMATCH, 2, 1, 4, 1, 2)])

    def test_surviving_seat_zero_is_a_valid_speaker_proposal_and_vote(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 2})
        g.nominate(0, 1, "席1が怪しい。")
        g.nominate(3, 0, "先に席0を処刑しよう。")
        g.nominate(4, 1, "席1にしたい。")
        for actor in range(10):
            g.vote(actor, {0: 2, 3: 1}.get(actor, 0))
        self.assertCountEqual(reasons(g, K.MISMATCH), [
            VoteReason(K.MISMATCH, 2, 1, 0, 2, 1),
            VoteReason(K.MISMATCH, 2, 1, 3, 1, 0),
            VoteReason(K.MISMATCH, 2, 1, 4, 0, 1),
        ])

    def test_promised_black_outranks_mismatch_and_repetitions_add_no_evidence(self):
        g = morning()
        for _ in range(2):
            g.claim(4, Claim(Role.SEER, 1, 1, True))
            g.nominate(4, 1, "席1が私の●。")
        g.speak(6, "席4が席1に●を出したよ。")
        g.nominate(6, 1, "黒が出た席1に投票したい。")
        execute(g, 3)
        observed = vote_reasons(g.view().events)
        self.assertIsInstance(observed, tuple)
        self.assertEqual([r for r in observed if r.actor == 4],
                         [VoteReason(K.BLACK_DODGE, 2, 1, 4, 3, 1)])
        self.assertEqual([r for r in observed if r.actor == 6],
                         [VoteReason(K.MISMATCH, 2, 1, 6, 3, 1)])
        without_claims = vote_reasons(g.view().events, use_claims=False)
        self.assertEqual([r for r in without_claims if r.actor == 4],
                         [VoteReason(K.MISMATCH, 2, 1, 4, 3, 1)])

    def test_black_without_a_standing_proposal_is_not_a_broken_promise(self):
        g = morning()
        for actor in (4, 9):
            g.claim(actor, Claim(Role.SEER, 1, 1, True))
        g.nominate(4, 1, "席1が●。")
        g.nominate(4, 3, "最後の狼かもしれないので、先に席3。")
        execute(g, 3)
        self.assertFalse(reasons(g, K.BLACK_DODGE))
        self.assertFalse(reasons(g, K.MISMATCH))

    def test_withdrawal_or_role_switch_before_the_vote_clears_the_white(self):
        for change in (Claim(Role.SEER, retract=True), Claim(Role.MEDIUM)):
            with self.subTest(change=change):
                g = morning()
                g.claim(4, Claim(Role.SEER, 1, 3, False))
                g.claim(4, change)
                execute(g, 3)
                self.assertFalse(reasons(g, K.WHITE_VOTE))

    def test_later_statements_cannot_rewrite_a_published_ballot(self):
        g = morning()
        g.claim(4, Claim(Role.SEER, 1, 3, False))
        execute(g, 3)
        expected = [VoteReason(K.WHITE_VOTE, 2, 1, 4, 3)]
        self.assertEqual(reasons(g, K.WHITE_VOTE), expected)
        g.resolve_night(attack=6, guards={6: 4}, divinations={4: 1})
        g.claim(4, Claim(Role.SEER, retract=True))
        g.claim(9, Claim(Role.SEER, 1, 3, False))  # A late report about night one.
        g.nominate(9, 1, "席1を吊ろう。")
        execute(g, 1)
        self.assertEqual(reasons(g, K.WHITE_VOTE), expected)
        self.assertFalse(reasons(g, K.MISMATCH))

    def test_conflicting_reports_do_not_establish_a_white_verdict(self):
        g = morning()
        g.claim(4, Claim(Role.SEER, 1, 3, False))
        g.claim(4, Claim(Role.SEER, 1, 3, True))
        execute(g, 3)
        self.assertFalse(reasons(g, K.WHITE_VOTE))

    def test_claims_carry_over_but_proposals_do_not(self):
        g = morning()
        g.claim(4, Claim(Role.SEER, 1, 3, False))
        g.nominate(4, 1, "今日は席1。")
        execute(g, 1)
        g.resolve_night(attack=6, guards={6: 4}, divinations={4: 2})
        execute(g, 3)
        self.assertEqual(reasons(g, K.WHITE_VOTE), [VoteReason(K.WHITE_VOTE, 3, 1, 4, 3)])
        self.assertFalse(reasons(g, K.MISMATCH))


class RunoffTests(unittest.TestCase):
    # Seats 1 and 2 start tied at three votes each. Seat 3 voted for 1.
    tie = (2, 1, 1, 1, 2, 2, 3, 4, 5)

    def test_pivotal_switch_has_its_own_round_and_does_not_reuse_the_nomination(self):
        g = morning()
        g.nominate(3, 1, "席1に投票する。")
        ballot(g, self.tie)
        self.assertFalse(reasons(g, K.RESCUE))
        # 3 changes 1 -> 2. Seat 6 leaves the tie. Result is 3 votes to 2.
        ballot(g, (2, 1, 2, 1, 2, 7, 3, 4, 5))
        self.assertEqual(reasons(g, K.RESCUE), [VoteReason(K.RESCUE, 2, 2, 3, 2, 1)])
        self.assertFalse(reasons(g, K.MISMATCH))

    def test_switch_is_not_a_rescue_if_the_result_is_still_tied_or_a_landslide(self):
        for runoff in (
            (2, 1, 2, 1, 1, 2, 3, 4, 5),  # 3 and 5 swap. No execution.
            (2, 1, 2, 2, 2, 2, 2, 2, 2),  # No single switch was decisive.
        ):
            with self.subTest(runoff=runoff):
                g = morning()
                ballot(g, self.tie)
                ballot(g, runoff)
                self.assertFalse(reasons(g, K.RESCUE))

    def test_compare_with_the_immediately_preceding_round(self):
        g = morning()
        ballot(g, self.tie)
        ballot(g, (2, 1, 2, 1, 1, 2, 3, 4, 5))  # 3 changed to 2, still tied.
        ballot(g, (2, 1, 2, 1, 7, 2, 3, 4, 5))  # 3 held. Only 5 changed, to 7.
        self.assertFalse(reasons(g, K.RESCUE))

    def test_a_tied_voter_switching_to_save_themselves_is_exempt(self):
        g = morning()
        ballot(g, (2, 3, 1, 1, 1, 2, 2, 3, 3))  # 1, 2 and 3 tied at three.
        ballot(g, (3, 3, 1, 1, 2, 2, 2, 3, 3))  # 1 changes 2 -> 3. Seat 3 wins 4:3.
        self.assertFalse(reasons(g, K.RESCUE))
