"""Reason about a defense without letting the public learn the listener's cards."""

import unittest
from dataclasses import replace

from examples import debate, rebuttal
from momokuri import (
    Claim, Game, Phase, RebuttalKind as Kind, Role as R, Speech, decide, infer,
    propose_reaction, propose_rebuttal, vote_reasons,
)
from momokuri.autoplay import _discuss
from tests.test_game import A, B, C, execute


def reply_to_vote(game, accuser):
    reason = vote_reasons(game.view().events)[0]
    game.challenge(accuser, reason)
    game.rebut(reason.actor, propose_rebuttal(game.view(reason.actor)))


class ListenerTests(unittest.TestCase):
    def test_return_vote_is_soft_and_reaches_the_next_decision(self):
        game = rebuttal.position()
        game.challenge(7, vote_reasons(game.view().events)[0])
        before = game.view(3)
        own = infer(game.view(1))
        game.rebut(1, propose_rebuttal(game.view(1)))
        after = game.view(3)
        left, right = infer(before), infer(after)
        self.assertEqual(infer(after, use_rebuttals=False), left)
        self.assertEqual(infer(after, use_votes=False), infer(before, use_votes=False))
        self.assertEqual(own, infer(game.view(1)))
        self.assertEqual((left._possible, left.deductions), (right._possible, right.deductions))
        self.assertEqual(right.assessments[0].reply.kind, Kind.RETURN)
        self.assertLess(right.probability({1: R.WOLF}), left.probability({1: R.WOLF}))
        self.assertGreater(right.probability({1: R.WOLF}), 0)

        def priority(view):
            return next(o.priority for o in decide(view, samples=1).ranking if o.target == 1)
        self.assertLess(priority(after), priority(before))
        self.assertAlmostEqual(priority(after), right.probability({1: R.WOLF}))

    def test_bystander_speaks_once_and_comment_is_not_more_evidence(self):
        g = rebuttal.position()
        reply_to_vote(g, 7)
        for seat in (1, 7, 6):
            self.assertIsNone(propose_reaction(g.view(seat)))
        with self.assertRaises(ValueError):
            propose_reaction(g.view())
        view = g.view(3)
        text = propose_reaction(view)
        self.assertIn("第2回", text)
        self.assertIn("弱まった", text)
        self.assertNotIn("%", text)
        g.speak(3, text)
        self.assertEqual(infer(g.view(3)), infer(view))
        self.assertIsNone(propose_reaction(g.view(5)))
        self.assertIsNone(g.view().events[-1].nomination)
        self.assertIsNone(propose_reaction(replace(view, phase=Phase.VOTING)))

    def test_bare_denial_is_neutral(self):
        g = debate.position()
        reply_to_vote(g, 3)
        view = g.view(7)
        self.assertEqual(view.events[-1].rebuttal.kind, Kind.CHANGE)
        self.assertIsNone(propose_reaction(view))
        self.assertEqual(infer(view), infer(view, use_rebuttals=False))

    def test_replay_cannot_smuggle_in_an_invented_return_vote(self):
        game = debate.position()
        reply_to_vote(game, 3)
        view = game.view(7)
        last = view.events[-1]
        forged = replace(last, rebuttal=replace(last.rebuttal, kind=Kind.RETURN, round=2))
        with self.assertRaisesRegex(ValueError, "rebuttal"):
            infer(replace(view, events=view.events[:-1] + (forged,)))

    def test_same_claim_gets_opposite_reactions_and_a_neutral_listener(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.claim(1, Claim(R.SEER, 1, 9, False))
        for seat in sorted(g.alive):
            g.vote(seat, 9 if seat == 1 else (1 if seat == 7 else 7))
        g.resolve_night(attack=8, guards={6: 4}, divinations={4: 5})
        reply_to_vote(g, 5)
        self.assertEqual(g.view().events[-1].rebuttal.kind, Kind.NON_WOLF)
        for seat, direction in ((9, -1), (4, 1), (3, 0)):
            v = g.view(seat)
            self.assertEqual(v.events, g.view().events)
            prior, after = infer(v, use_rebuttals=False), infer(v)
            self.assertEqual(after.assessments[0].points, direction / 2)
            self.assertEqual(after._possible, prior._possible)
            shift = after.probability({1: R.WOLF}) - prior.probability({1: R.WOLF})
            if direction:
                self.assertGreater(shift * direction, 0)
            else:
                self.assertEqual(shift, 0)
            self.assertEqual(infer(v, use_claims=False).assessments, ())
        # The target must not endorse the accusation against themselves.
        self.assertIsNone(propose_reaction(g.view(9)))
        self.assertEqual(infer(g.view(2)).probability({1: R.WOLF}), 1)

    def test_retraction_and_own_bluff_cannot_reinforce_a_white(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.claim(9, Claim(R.SEER, 1, 3, False))
        g.nominate(6, 3, "席3が気になる。")
        g.rebut(3, propose_rebuttal(g.view(3)))
        self.assertLess(infer(g.view(5)).assessments[0].points, 0)
        self.assertGreater(infer(g.view(4)).assessments[0].points, 0)
        self.assertEqual(infer(g.view(4)).probability({3: R.WOLF}), 0)
        for seat in (3, 9):
            self.assertFalse(infer(g.view(seat)).assessments)
        g.claim(9, Claim(R.SEER, retract=True))
        self.assertFalse(infer(g.view(5)).assessments)
        g.claim(9, Claim(R.SEER, 1, 3, False))
        self.assertEqual(infer(g.view(5)), infer(g.view(5), use_rebuttals=False))

    def test_last_wolf_uses_the_electorate_not_current_survivors(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=9, guards={6: 4}, divinations={4: 2})
        g.claim(4, Claim(R.SEER, 2, 2, True))
        g.nominate(4, 2, "今日は席2を吊りたい。")
        execute(g, 8)  # Fox was still alive during that vote.
        g.resolve_night(attack=3, guards={6: 4}, divinations={4: 5})
        reply_to_vote(g, 6)
        self.assertEqual(g.view().events[-1].rebuttal.kind, Kind.LAST_WOLF)
        view = g.view(5)
        score, = infer(view).assessments
        self.assertGreater(score.support, 0)
        self.assertFalse(infer(view, use_votes=False).assessments)
        self.assertFalse(infer(view, use_claims=False).assessments)

    def test_no_public_endorsement_of_a_conflicting_cover(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        g.claim(4, Claim(R.SEER, 1, 1, True))
        g.claim(6, Claim(R.SEER, 1, 1, False))
        g.nominate(3, 2, "席2を推すよ。")
        execute(g, 1)
        g.resolve_night(attack=9, divinations={4: 2}, guards={6: 4})
        reply_to_vote(g, 5)
        self.assertEqual(g.view().events[-1].rebuttal.kind, Kind.FOLLOW_BLACK)
        self.assertLess(infer(g.view(6)).assessments[0].points, 0)
        self.assertIsNone(propose_reaction(g.view(6)))

    def test_discussion_answers_challenge_without_forcing_a_vote(self):
        g = debate.position()
        _discuss(g, seed=0)
        events = g.view().events
        questions = [(i, e) for i, e in enumerate(events) if isinstance(e, Speech) and e.reason]
        self.assertTrue(questions)
        for i, e in questions:
            answer = events[i + 1]
            self.assertEqual(answer.actor, e.nomination)
            self.assertIsNotNone(answer.rebuttal)
            self.assertIsNone(answer.nomination)
            self.assertIsNone(g.view(answer.actor).own_vote)

    def test_opening_survivor_is_not_always_a_fox(self):
        for variant, roles, reply in (("A", A, Kind.OPENING_FOX), ("B", B, Kind.CHANGE)):
            g = Game(variant, roles=roles)
            g.resolve_night(divinations={4: 1, 5: 2} if variant == "A" else {4: 1})
            self.assertIn(0, g.alive)
            g.nominate(3, 2, "席2を推すよ。")
            execute(g, 0)
            if variant == "A":
                g.resolve_night(attack=7, guards={6: 5}, divinations={4: 3, 5: 1})
            else:
                g.resolve_night(attack=7, divinations={4: 3})
            reply_to_vote(g, 1)
            self.assertEqual(g.view().events[-1].rebuttal.kind, reply)

    def test_two_seers_are_possible_in_a_and_a_late_third_cannot_explain_a_vote(self):
        for timing in ("late", "before"):
            g = Game("A", roles=A)
            g.resolve_night(divinations={4: 1, 5: 2})
            for seat in (4, 5):
                g.claim(seat, Claim(R.SEER))
            if timing == "before":
                g.claim(1, Claim(R.SEER))
            g.nominate(3, 2, "席2を推すよ。")
            execute(g, 5)
            g.resolve_night(attack=7, guards={6: 4}, divinations={4: 3})
            if timing == "late":
                g.claim(1, Claim(R.SEER))
            reply_to_vote(g, 6)
            answer = g.view().events[-1]
            if timing == "before":
                self.assertEqual(answer.rebuttal.kind, Kind.CONTESTED)
                prior, after = infer(g.view(8), use_rebuttals=False), infer(g.view(8))
                self.assertAlmostEqual(after.assessments[0].support, 1 - prior.credibility()[5])
                self.assertFalse(infer(g.view(8), use_claims=False).assessments)
            else:
                self.assertEqual(answer.rebuttal.kind, Kind.CHANGE)
