"""The same earlier ballot must look identical after later nights and public debate."""

from dataclasses import FrozenInstanceError
import json
from random import Random
import unittest

from examples import discussion, rebuttal
from examples.benchmark import _record
from examples.evaluate_discussion import evaluate
from examples.evaluate_votes import _snapshots
from momokuri import (
    Claim, Game, Phase, Preference, Role as R, Rules, decide, infer, propose_nomination,
    propose_plan, recall,
)
from momokuri.memory import preface
from momokuri.strategy import _rank
from tests.test_game import B, C, execute, swap


class MemoryTests(unittest.TestCase):
    def test_turn_against_previous_endorsement_with_a_real_ballot(self):
        game = discussion.position()
        view = game.view(3)
        history = recall(view)
        self.assertEqual(history.proposals, ((2, 2),))
        self.assertEqual(history.endorsements, ((2, 1),))
        self.assertEqual(history.votes, ((2, 1, 2),))
        yesterday, = history.outlooks
        self.assertGreater(dict(yesterday.credibility)[1], infer(view).credibility()[1])
        self.assertLess(dict(yesterday.suspicion)[1], infer(view).hostility(1))
        proposal = propose_plan(view)
        self.assertEqual((proposal.previous, proposal.target), (2, 1))
        self.assertIn("2日目は席1の話を信じた", proposal.text)
        self.assertIn("初回は席8", proposal.text)
        self.assertNotIn("%", proposal.text)
        self.assertEqual(propose_nomination(view), (1, proposal.text))
        game.challenge(3, proposal.reason, recall=True)
        self.assertEqual(game.view().events[-1].text, proposal.text)
        self.assertIsNone(propose_plan(game.view(3)))
        self.assertEqual(recall(game.view(3)).outlooks, history.outlooks)
        with self.assertRaises(FrozenInstanceError):
            yesterday.day = 9

    def test_night_private_readings_and_later_co_never_rewrite_earlier_thoughts(self):
        memories = []
        for target in (2, 7):
            game = Game("C", roles=C)
            game.resolve_night(divinations={4: 1})
            game.claim(8, Claim(R.SEER, 1, 2, False))
            game.nominate(4, 1, "席1を推すよ")
            expected = infer(game.view(4))
            game.vote(4, 1)
            self.assertFalse(recall(game.view(4)).votes)
            self.assertFalse(recall(game.view(5)).outlooks)
            for seat in sorted(game.alive - {4}):
                game.vote(seat, 1 if seat != 1 else 3)
            game.resolve_night(attack=3, guards={6: 4}, divinations={4: target})
            game.claim(8, Claim(R.SEER, retract=True))
            old = recall(game.view(4)).outlooks[0]
            self.assertEqual(dict(old.credibility), expected.credibility())
            self.assertEqual(dict(old.suspicion)[2], expected.hostility(2))
            memories.append(old)
        self.assertEqual(*memories)

    def test_revotes_keep_separate_rounds_but_only_one_pre_vote_snapshot(self):
        g = rebuttal.position()
        memory = recall(g.view(1))
        self.assertEqual(memory.proposals, ((2, 2),))
        self.assertEqual(memory.votes, ((2, 1, 6), (2, 2, 2)))
        self.assertEqual(len(memory.outlooks), 1)
        self.assertFalse(preface(g.view(1), 3))  # Prior proposal was executed.

    def test_revival_restores_the_correct_history_without_a_vote_while_dead(self):
        g = Game("C", roles=C, rules=Rules(revival_rate=1))
        g.resolve_night(divinations={4: 1})
        g.nominate(3, 2, "席2を疑う")
        execute(g, 3)
        g.resolve_night(attack=9, divinations={4: 2}, guards={6: 4})
        execute(g, 8)
        g.resolve_night(attack=5, divinations={4: 1}, guards={6: 4}, revive=3)
        self.assertIn(3, g.alive)
        memory = recall(g.view(3))
        self.assertEqual([s.day for s in memory.outlooks], [2])
        self.assertEqual(memory.votes, ((2, 1, 1),))
        self.assertEqual(memory.proposals, ((2, 2),))
        self.assertIn("2日目は席2", preface(g.view(3), 1))

    def test_public_endorsement_is_not_proof_and_must_have_a_witness(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        g.claim(4, Claim(R.SEER, 1, 1, True))
        for witness in (True, 3, 5, -1, 4.0):
            with self.assertRaises(ValueError):
                g.nominate(3, 1, "信用してる", trust=witness)
        with self.assertRaises(ValueError):
            g.nominate(3, 4, "信用してる", trust=4)
        before = infer(g.view(7))
        g.speak(3, "席4の話を信用してるよ。", trust=4)
        self.assertEqual(infer(g.view(7)), before)
        self.assertEqual(recall(g.view(3)).endorsements, ((2, 4),))
        self.assertFalse(recall(g.view(7)).endorsements)
        g.claim(4, Claim(R.SEER, retract=True))
        self.assertIn("席4", preface(g.view(3), 4))
        with self.assertRaises(ValueError):
            g.speak(3, "引用", trust=4)

    def test_only_current_opening_ballot_has_a_consistency_bonus(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 3})

        def priority():
            return next(o.priority for o in decide(g.view(3), samples=1).ranking if o.target == 2)
        before = priority()
        g.nominate(3, 2, "今日は席2に投票したい。")
        self.assertAlmostEqual(priority() - before, 0.2)
        for i in sorted(g.alive):
            g.vote(i, i % 9 + 1)
        self.assertEqual(g.round, 2)
        self.assertAlmostEqual(priority(), infer(g.view(3)).probability({2: R.WOLF}))
        execute(g, 1)
        g.resolve_night(attack=8, divinations={4: 2})
        self.assertAlmostEqual(priority(), infer(g.view(3)).probability({2: R.WOLF}))

    def test_pairwise_recheck_honors_a_tied_proposal_but_not_a_clear_loss(self):
        win, loss = Preference.WIN, Preference.LOSS
        # Seat 2 and seat 1 have the same win rate. Seat 2 loses a paired
        # comparison to seat 3 because their wins overlap more often.
        outcomes = {1: [loss] * 7 + [win] * 5 + [loss] * 4,
                    2: [win] * 5 + [loss] * 11, 3: [win] * 7 + [loss] * 9}
        priorities = {1: 0.3, 2: 0.5, 3: 0.1}
        plain, _ = _rank(outcomes, priorities, Random(0))
        ranked, criterion = _rank(outcomes, priorities, Random(0), declared=2)
        self.assertEqual((plain[0].target, ranked[0].target, criterion), (1, 2, "commitment"))
        outcomes[2] = [win] * 3 + [loss] * 13
        ranked, _ = _rank(outcomes, priorities, Random(0), declared=2)
        self.assertNotEqual(ranked[0].target, 2)

    def test_replay_includes_endorsements_and_recreates_private_tactics(self):
        g = discussion.position()
        plan = propose_plan(g.view(3))
        g.challenge(3, plan.reason, recall=True)
        expected = g.view()
        execute(g, 1)
        g.resolve_night(attack=3)
        execute(g, 2)
        row = json.loads(json.dumps(_record(g, 0, "talk")))
        self.assertEqual(list(_snapshots(row))[0], expected)
        results = evaluate({"games": [row]})
        self.assertEqual(results["overall"]["revised"], 1)
        self.assertEqual(results["lines"][0]["tactic"], "bus")
        self.assertNotIn("tactic", row["nominations"][0])
        self.assertIs(g.phase, Phase.ENDED)
        for view in (g.view(), g.view(3), None):
            with self.assertRaises(ValueError):
                recall(view)
