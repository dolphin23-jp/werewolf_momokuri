"""A rebuttal must answer a real, public challenge in the current discussion."""

from dataclasses import FrozenInstanceError, replace
import unittest

from examples.debate import position
from momokuri import (
    Ballot, Claim, Game, Phase, Rebuttal, RebuttalKind, Role, Speech, VoteReason,
    propose_rebuttal, propose_statement, vote_reasons,
)
from tests.test_game import C, execute, swap


class RebuttalGameTests(unittest.TestCase):
    def challenge(self, game):
        reason = propose_statement(game.view(3))
        self.assertIsInstance(reason, VoteReason)
        self.assertEqual(reason.actor, 1)
        game.challenge(3, reason)
        reply = propose_rebuttal(game.view(1))
        self.assertIsInstance(reply, Rebuttal)
        self.assertIs(reply.kind, RebuttalKind.CHANGE)
        return reply

    def rejected(self, game, actor, reply, **changes):
        before = game.view()
        with self.assertRaises(ValueError):
            game.rebut(actor, replace(reply, **changes) if changes else reply)
        self.assertEqual(game.view(), before)

    def test_ordinal_counts_todays_speech_and_reply_is_not_a_vote_or_proposal(self):
        g = position()
        g.speak(5, "昨日の投票を確認しよう。")
        for seat in (1, 2, 5, 6):
            g.silence(seat)
        g.claim(7, Claim(Role.NOBLE))
        reply = self.challenge(g)
        self.assertEqual(reply.reply_to, 3)
        with self.assertRaises(FrozenInstanceError):
            reply.reply_to = 1
        g.speak(9, "説明を聞きたい。")
        before = g.view()
        g.rebut(1, reply)
        after = g.view()
        self.assertEqual(after.events[:-1], before.events)
        event = after.events[-1]
        self.assertIsInstance(event, Speech)
        self.assertEqual((event.day, event.actor, event.rebuttal), (3, 1, reply))
        self.assertTrue(event.text.strip())
        self.assertIsNone(event.claim)
        self.assertIsNone(event.nomination)
        self.assertIsNone(event.reason)
        self.assertEqual(event.minutes, min(60, 15 * ((len(event.text) + 19) // 20)))
        self.assertEqual(after.minutes, before.minutes - event.minutes)
        self.assertEqual(vote_reasons(after.events), vote_reasons(before.events))
        self.assertTrue(all(g.view(i).own_vote is None for i in g.alive))

    def test_past_vote_free_text_and_plain_nomination_are_not_challenges(self):
        reference = position()
        reply = self.challenge(reference)
        text = reference.view().events[-1].text
        for kind in ("none", "quote", "nomination"):
            with self.subTest(kind=kind):
                g = position()
                if kind == "quote":
                    g.speak(3, text)
                elif kind == "nomination":
                    g.nominate(3, 1, text)
                self.assertIsNone(propose_rebuttal(g.view(1)))
                self.rejected(g, 1, reply)

    def test_only_the_accused_can_reply_and_only_to_a_valid_speech(self):
        g = position()
        reply = self.challenge(g)
        for actor in (2, 3, 4, True, -1):
            with self.subTest(actor=actor):
                self.rejected(g, actor, reply)
        for actor in (2, 3, 4):
            self.assertIsNone(propose_rebuttal(g.view(actor)))
        for bad in (None, "反論", g.view().events[-1].reason):
            self.rejected(g, 1, bad)
        for field, invalid in (
            ("reply_to", (0, -1, 2, 1.0, True)), ("kind", (reply.kind.value, None)),
            ("source", (-1, True, 1.0)), ("round", (0, True, 1.0)),
        ):
            for value in invalid:
                with self.subTest(field=field, value=value):
                    self.rejected(g, 1, reply, **{field: value})

    def test_valid_ids_still_need_the_cited_public_evidence(self):
        g = position()
        reply = self.challenge(g)
        for fields in (
            dict(kind=RebuttalKind.RETURN, round=2),
            dict(kind=RebuttalKind.EARLIER, round=1),
            dict(kind=RebuttalKind.FOLLOW_BLACK, source=5),
            dict(kind=RebuttalKind.WHITE_REPORT, source=3),
            dict(kind=RebuttalKind.LAST_WOLF),  # No fox in B.
            dict(source=2), dict(round=1),
        ):
            with self.subTest(fields=fields):
                self.rejected(g, 1, reply, **fields)

    def test_repeating_the_same_incident_does_not_reopen_the_defense(self):
        g = position()
        reply = self.challenge(g)
        reason = g.view().events[-1].reason
        g.rebut(1, reply)
        self.rejected(g, 1, reply)
        self.assertIsNone(propose_rebuttal(g.view(1)))
        g.challenge(5, reason)
        self.assertIsNone(propose_rebuttal(g.view(1)))
        self.rejected(g, 1, reply, reply_to=3)

    def test_last_quarter_hour_closes_discussion_without_opening_pending_votes(self):
        g = position()
        reply = self.challenge(g)
        g.vote(3, 2)
        while g.minutes > 15:
            g.speak(5, "続けて。")
        g.rebut(1, reply)
        self.assertEqual((g.phase, g.minutes), (Phase.VOTING, 0))
        self.assertEqual(g.view().events[-1].minutes, 15)
        self.assertEqual(g.view(3).own_vote, 2)
        self.assertIsNone(g.view(1).own_vote)
        self.assertFalse(any(isinstance(e, Ballot) and e.day == 3 for e in g.view().events))

    def test_old_reply_is_invalid_outside_day_and_after_the_next_dawn(self):
        g = position()
        reply = self.challenge(g)
        g.open_voting()
        for phase in (Phase.VOTING, Phase.NIGHT, Phase.DAY, Phase.ENDED):
            with self.subTest(phase=phase):
                self.assertIs(g.phase, phase)
                self.assertIsNone(propose_rebuttal(g.view(1)))
                self.rejected(g, 1, reply)
            if phase is Phase.VOTING:
                execute(g, 6)
            elif phase is Phase.NIGHT:
                g.resolve_night(attack=3)
                g.speak(5, "昨日の話は覚えているよ。")  # Same ordinal, new day.
            elif phase is Phase.DAY:
                execute(g, 5)

    def test_a_public_white_defense_cannot_expose_the_true_seer_or_a_pending_vote(self):
        real = Game("C", roles=C)
        bluff = Game("C", roles=swap(C, 4, 9))
        real.resolve_night(divinations={4: 3})
        bluff.resolve_night(divinations={9: 2})
        self.assertNotEqual(real.view(4).private, bluff.view(4).private)
        for game, pending in ((real, 1), (bluff, 3)):
            game.claim(4, Claim(Role.SEER, 1, 3, False))
            game.claim(1, Claim(Role.SEER, 1, 3, True))
            game.vote(6, pending)
            reply = propose_rebuttal(game.view(3))
            self.assertEqual(reply, Rebuttal(2, RebuttalKind.WHITE_REPORT, source=4))
            game.rebut(3, reply)
            self.assertEqual(game.view(6).own_vote, pending)
            self.assertFalse(game.view().known_roles or game.view().private)
        self.assertEqual(real.view(), bluff.view())
        self.assertEqual(real.view(3), bluff.view(3))

    def test_white_must_be_about_the_responder_and_still_active(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.claim(9, Claim(Role.SEER, 1, 5, False))
        g.claim(4, Claim(Role.SEER, 1, 3, False))
        g.claim(1, Claim(Role.SEER, 1, 3, True))
        reply = propose_rebuttal(g.view(3))
        self.assertEqual(reply, Rebuttal(3, RebuttalKind.WHITE_REPORT, source=4))
        self.rejected(g, 3, reply, source=9)
        g.claim(4, Claim(Role.SEER, retract=True))
        self.assertIsNone(propose_rebuttal(g.view(3)))
        self.rejected(g, 3, reply)

    def test_medium_witness_must_cite_the_night_of_the_execution(self):
        for night in (2, 3):
            with self.subTest(night=night):
                g = position()
                execute(g, 6)  # Executed on day 3. Seat 1 voted for 6.
                g.resolve_night(attack=3)
                g.claim(5, Claim(Role.MEDIUM, night, 6, True))
                g.nominate(2, 1, "席1に投票したい。")
                reply = Rebuttal(2, RebuttalKind.MEDIUM_REPORT, source=5)
                if night == 2:
                    self.assertIsNone(propose_rebuttal(g.view(1)))
                    self.rejected(g, 1, reply)
                else:
                    self.assertEqual(propose_rebuttal(g.view(1)), reply)
                    g.rebut(1, reply)

    def test_reissued_identical_black_does_not_reopen_the_withdrawn_speech(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.claim(4, Claim(Role.SEER, 1, 3, False))
        black = Claim(Role.SEER, 1, 3, True)
        g.claim(1, black)
        original = propose_rebuttal(g.view(3))
        self.assertEqual(original, Rebuttal(2, RebuttalKind.WHITE_REPORT, source=4))
        g.claim(1, Claim(Role.SEER, retract=True))
        self.assertIsNone(propose_rebuttal(g.view(3)))
        g.claim(1, black)
        self.rejected(g, 3, original)
        self.assertEqual(propose_rebuttal(g.view(3)), replace(original, reply_to=4))

    def test_answer_to_a_first_ballot_and_a_runoff_are_distinct_incidents(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.nominate(3, 2, "席2に入れる。")
        for votes in ((2, 1, 1, 1, 2, 2, 3, 4, 5), (2, 1, 2, 1, 2, 7, 3, 4, 5)):
            for actor, target in enumerate(votes, 1):
                g.vote(actor, target)
        g.resolve_night(attack=9, divinations={4: 1}, guards={6: 4})
        first, runoff = vote_reasons(g.view().events)
        g.challenge(5, first)
        reply = propose_rebuttal(g.view(3))
        self.assertEqual(reply, Rebuttal(1, RebuttalKind.RETURN, round=2))
        self.rejected(g, 3, reply, round=1)
        self.rejected(g, 3, reply, round=3)
        g.rebut(3, reply)
        g.challenge(6, runoff)
        self.assertEqual(propose_rebuttal(g.view(3)), Rebuttal(3, RebuttalKind.BREAK_TIE))

    def test_only_an_uninterrupted_black_from_before_the_vote_can_explain_it(self):
        for timing in ("before", "late", "reissued"):
            with self.subTest(timing=timing):
                g = Game("C", roles=C)
                g.resolve_night(divinations={4: 1})
                black = Claim(Role.SEER, 1, 1, True)
                if timing != "late":
                    g.claim(4, black)
                g.nominate(3, 2, "席2を疑う。")
                execute(g, 1)
                g.resolve_night(attack=9, divinations={4: 2}, guards={6: 4})
                if timing == "reissued":
                    g.claim(4, Claim(Role.SEER, retract=True))
                if timing != "before":
                    g.claim(4, black)
                g.challenge(5, vote_reasons(g.view().events)[0])
                reply = propose_rebuttal(g.view(3))
                if timing == "before":
                    self.assertEqual(reply, Rebuttal(1, RebuttalKind.FOLLOW_BLACK, source=4))
                    g.rebut(3, reply)
                else:
                    self.assertIs(reply.kind, RebuttalKind.CHANGE)
                    self.rejected(g, 3, reply, kind=RebuttalKind.FOLLOW_BLACK, source=4)
