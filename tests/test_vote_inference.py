"""Link public observations to soft beliefs, actual proposals and auditable speech."""

from dataclasses import replace
import unittest

from examples.debate import position
from momokuri import (
    Ballot, Claim, Game, Phase, ReasonKind, Role as R, Speech, VoteReason,
    infer, propose_nomination, propose_statement, vote_reasons,
)
from momokuri._forecast import Signals
from momokuri.autoplay import _discuss
from momokuri.votes import pivotal
from tests.test_game import C, F, execute


class VoteInferenceTests(unittest.TestCase):
    def test_a_contradiction_changes_weights_but_cannot_rule_out_the_claim(self):
        view = position().view(3)
        before = infer(view, use_votes=False)
        after = infer(view)
        self.assertEqual((after.count, after.deductions), (before.count, before.deductions))
        self.assertEqual(before.vote_reasons, ())
        self.assertEqual(after.vote_reasons, (VoteReason(ReasonKind.BLACK_DODGE, 2, 1, 1, 8, 2),))
        self.assertLess(after.credibility()[1], before.credibility()[1])
        self.assertGreater(after.credibility()[1], 0)
        self.assertGreater(after.probability({1: R.WOLF}), before.probability({1: R.WOLF}))
        self.assertTrue(after.allows({1: R.SEER, 2: R.WOLF}))
        self.assertTrue(after.allows({1: R.WOLF, 2: R.WOLF}))
        self.assertTrue(after.allows({1: R.MADMAN, 2: R.VILLAGER}))

    def test_decisive_vote_discounts_pair_but_permits_sacrifice(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        # 1, 3 and 4 execute 2 by one vote. 5 did not vote for 2.
        for i, target in enumerate((2, 9, 2, 2, 9, 7, 8, 6, 3), 1):
            g.vote(i, target)
        self.assertEqual(g.view().events[-1].executed, 2)
        p = infer(g.view())
        partners = p.probability({1: R.WOLF, 2: R.WOLF})
        self.assertGreater(partners, 0)
        self.assertAlmostEqual(8 * partners, p.probability({5: R.WOLF, 2: R.WOLF}))
        self.assertTrue(p.allows({1: R.WOLF, 2: R.WOLF}))

    def test_repeated_rounds_do_not_stack_and_own_statement_cannot_persuade_self(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        g.nominate(3, 4, "席4が気になる")
        for n in (1, 2, 3):
            for actor in sorted(g.alive):
                g.vote(actor, 1 if actor == 9 else actor + 1)
            if n == 1:
                first = infer(g.view())
            self.assertEqual(first, infer(g.view()))
        self.assertEqual(first.vote_reasons, ())
        # Voter 3 can change the public proposal, but gains no personal
        # evidence from the inconsistency of their own vote.
        view = g.view(3)
        changed = replace(view, events=tuple(
            replace(e, nomination=1) if isinstance(e, Speech) else e for e in view.events
        ))
        self.assertEqual(infer(view), infer(changed))
        self.assertEqual(infer(changed).vote_reasons, ())
        self.assertEqual(len(vote_reasons(changed.events)), 1)

    def test_pending_votes_and_a_late_free_text_quote_are_not_new_evidence(self):
        game = position()
        before = infer(game.view(3))
        game.vote(1, 3)
        game.speak(7, "席1が席2に投票すると言っていたよ")
        self.assertEqual(before, infer(game.view(3)))
        self.assertEqual(before, infer(game.view(3), use_claims=True, use_votes=True))

    def test_only_repeated_or_pivotal_plain_mismatches_earn_weight(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        for day, executed in ((2, 8), (3, 7)):
            if day == 3:
                g.resolve_night(attack=9, guards={6: 4}, divinations={4: 2})
            g.nominate(1, 2, "席2を推す")
            execute(g, executed)
            view = g.view()
            silent = replace(view, events=tuple(e for e in view.events if not isinstance(e, Speech)))
            heard, baseline = infer(view), infer(silent)
            self.assertFalse(pivotal(heard.vote_reasons[-1], view.events))
            if day == 2:
                self.assertEqual(heard.distribution(1), baseline.distribution(1))
            else:
                self.assertGreater(heard.probability({1: R.WOLF}), baseline.probability({1: R.WOLF}))

    def test_spy_knows_wolves_but_not_the_other_way_around(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 3})
        # A cycle: seat 1 votes 2, while seat 9 votes 1.
        for i in range(1, 10):
            g.vote(i, i % 9 + 1)
        belief = infer(g.view())
        def odds(wolf):
            return belief.probability({1: R.SPY, wolf: R.WOLF, 5: R.WOLF})
        self.assertGreater(odds(2), 0)
        self.assertAlmostEqual(odds(2) * 2, odds(3))
        self.assertAlmostEqual(odds(9), odds(3))

    def test_known_white_cannot_become_a_wolf_due_to_voting_behavior(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.claim(3, Claim(R.SEER, 1, 7, False))
        execute(g, 7)
        seer = infer(g.view(4))
        self.assertEqual(seer.vote_reasons[0].kind, ReasonKind.WHITE_VOTE)
        self.assertEqual(seer.probability({3: R.WOLF}), 0)
        self.assertFalse(infer(g.view(4), use_claims=False).vote_reasons)


class PublicArgumentTests(unittest.TestCase):
    def test_ai_quotes_public_records_with_no_truth_marker_or_private_order(self):
        game = position()
        view = game.view(3)
        reason = propose_statement(view)
        self.assertEqual(reason, VoteReason(ReasonKind.BLACK_DODGE, 2, 1, 1, 8, 2))
        self.assertTrue(pivotal(reason, view.events))
        target, speech = propose_nomination(view)
        self.assertEqual(target, 1)
        game.challenge(3, reason)
        public = game.view()
        event = public.events[-1]
        self.assertEqual(event, Speech(3, 3, speech, event.minutes, nomination=1, reason=reason))
        self.assertEqual(public.minutes, view.minutes - event.minutes)
        self.assertFalse(public.known_roles or public.private)
        for fragment in ("2日目", "席1", "席2", "初回", "席8", "提案どおりなら"):
            self.assertIn(fragment, speech)
        self.assertIsNone(game.view(3).own_vote)
        self.assertIsNone(propose_statement(game.view(3)))
        self.assertEqual(Signals.from_view(game.view(1)).nominations[3], 1)
        self.assertEqual(infer(view), infer(game.view(3)))  # Citing is not a fresh observation.
        self.assertNotEqual(propose_statement(game.view(7)), reason)

    def test_forged_and_self_accusations_are_rejected_without_speaking(self):
        game = position()
        before = game.view()
        reason = vote_reasons(before.events)[0]
        for actor, bad in (
            (1, reason), (3, replace(reason, target=6)), (3, replace(reason, actor=True)),
            (3, replace(reason, day=3)), (3, replace(reason, kind=ReasonKind.RESCUE)),
            (3, replace(reason, other=5)), (3, None),
        ):
            with self.subTest(actor=actor, bad=bad), self.assertRaises(ValueError):
                game.challenge(actor, bad)
            self.assertEqual(game.view(), before)
        game.open_voting()
        with self.assertRaises(ValueError):
            game.challenge(3, reason)

    def test_autoplay_discussion_cites_each_incident_at_most_once(self):
        g = position()
        _discuss(g, seed=0)
        events = g.view().events
        arguments = [e for e in events if isinstance(e, Speech) and e.reason]
        self.assertTrue(arguments)
        self.assertEqual(len(arguments), len({e.reason for e in arguments}))
        for event in arguments:
            self.assertIn(event.reason, vote_reasons(events[:events.index(event)]))
            self.assertEqual(event.nomination, event.reason.actor)
            self.assertNotEqual(event.actor, event.nomination)
        self.assertFalse(any(isinstance(e, Ballot) and e.day == 3 for e in events))
        self.assertEqual(g.phase, Phase.DAY)
