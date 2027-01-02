"""Paired interventions on the same journal and independent listener checks."""
from dataclasses import replace
import unittest

from examples.persuasion_trial import checkpoint, proposal, fork
from momokuri import Claim, Role as R, debate, infer, judgment
from momokuri.events import Argument, Ballot, Speech
from momokuri.persuasion import Address, cues, personal_objection, review
from momokuri.record import Record, PHASE60
from tests.test_phase47 import opening


class PersuasionTests(unittest.TestCase):
    def test_same_order_different_case(self):
        r = checkpoint("C", 5, samples=1)
        for text, kind in [("席7を信じたい", "verify"), ("席7が少し気になる", "preserve")]:
            x = fork(r, text=text)
            s = x.session
            e = s.game.view().events[-1]
            a = e.argument
            self.assertIsInstance(a, Address)
            self.assertEqual((e.actor, a.listener, a.number), (2, 1, 8))
            self.assertEqual((a.target, a.alternative, a.kind), (4, 2, kind))
            self.assertIsNone(x._run(s.state)["review"])
            self.assertNotIn("狐勝ち", e.text)
            self.assertNotIn("predictions", x.export())
            p = s._predictions[0]
            self.assertIn("狐勝ち", p["aim"])
            self.assertNotIn("actual", p)
            self.assertGreater(p["alternative"], p["vote"])
            restored = Record.restore(x.export())
            self.assertEqual(restored.session._predictions, s._predictions)

    def test_same_proposal_different_objection(self):
        r = proposal()
        for issue, source, result, phrase in [("source", 5, "concede", "席5"),
                                             ("source", 2, "defend", "席5の1日目"),
                                             ("safety", None, "defend", "目安3吊り")]:
            x = fork(r, concern=issue, source=source)
            e = x.session.game.view().events[-1]
            self.assertEqual(e.argument.kind, result)
            self.assertIn(phrase, e.text)
            self.assertEqual(x.session._predictions[-1]["listener"], 1)
            self.assertEqual(Record.restore(x.export()).export(), x.export())

    def test_only_direct_testimony_is_removed(self):
        v = opening().view(3)
        full = infer(v)
        reduced = infer(v, omit_testimony=4)
        self.assertEqual(set(full.credibility()) - {4}, set(reduced.credibility()))
        self.assertNotEqual(full.probability({1:R.WOLF}), reduced.probability({1:R.WOLF}))
        self.assertEqual(full.probability({3:R.WOLF}), reduced.probability({3:R.WOLF}))
        self.assertEqual(full.credibility(), infer(v).credibility())

    def test_infer_conflict_and_forget_retracted_claim(self):
        g = opening()
        v = g.view(9)
        self.assertEqual(cues(v, 9, 1, 5), cues(g.view(3), 9, 1, 5))
        claim = Argument("pressure", 1, 5)
        e = Speech(v.day, 3, "根拠", 15, argument=claim)
        self.assertEqual(personal_objection(v, 4, e).source, 4)
        g.claim(4, Claim(R.SEER, retract=True))
        remaining = personal_objection(g.view(9), 4, e)
        self.assertEqual((remaining.concern, remaining.source), ("honest", 9))
        self.assertFalse(any(c.subject == 4 for c in cues(g.view(9), 9, 1, 5)))

    def test_condition_on_story_not_just_card(self):
        b = infer(opening().view(3))
        before = b.probability({1: R.WOLF})
        self.assertGreater(before, 0)
        self.assertLess(before, 1)
        white = b.assuming_story(9)
        self.assertAlmostEqual(sum(white.distribution(1).values()), 1)
        self.assertFalse(white.allows({1: R.WOLF}))
        self.assertAlmostEqual(white.probability({9: R.SEER}), 1)
        self.assertIsNone(white.assuming_story(4))
        self.assertAlmostEqual(b.assuming_story(4).probability({1: R.WOLF}), 1)
        self.assertEqual(before, b.probability({1: R.WOLF}))

    def test_cost_of_verifying_a_trusted_white(self):
        r = fork(checkpoint("C", 5, samples=1), text="席7を信じたい")
        x = fork(r, concern="honest", source=7)
        e = x.session.game.view().events[-1]
        self.assertEqual(e.argument.kind, "concede")
        self.assertIn("席4は狼じゃない", e.text)
        self.assertIn("犠牲", e.text)
        self.assertEqual(x.session._predictions[-1]["focus"], "○を吊る代償")

    def test_new_opinion_replaces_old(self):
        r = checkpoint("C", 5, samples=1)
        for text in ("席7が少し気になる", "席7を信じたい"):
            r.act(dict(type="speak", text=text))
        v = r.session._ai_view(2)
        signals = [c.concern for c in cues(v, 1, 4, 2) if c.subject == 7]
        self.assertEqual(signals, ["check"])

    def test_naming_does_not_buy_support(self):
        r = fork(checkpoint("C", 5, samples=1), text="席7を信じたい")
        v = r.session._ai_view(1)
        e = v.events[-1]
        a = e.argument
        plain = Argument(a.kind, a.target, a.alternative, a.probe, a.reply_to, a.witness)
        def assess(view):
            b = infer(view)
            return judgment.evaluate(view, b, debate.routes(view, b), debate._turns(view))
        other = replace(v, events=v.events[:-1]+(replace(e, argument=plain),))
        self.assertEqual(r._run(assess, v), r._run(assess, other))

    def test_defence_rechecked_without_source(self):
        r = fork(proposal(), concern="source", source=2)
        v = r.session._ai_view(1)
        def evaluate():
            b = infer(v)
            board = debate.routes(v, b)
            turns = debate._turns(v)
            before = judgment.evaluate(v, b, board, turns[:-1])
            after = judgment.evaluate(v, b, board, turns)
            return before[0], after[0]
        old, new = r._run(evaluate)
        self.assertIn("席2の申告の重みを外して", new.reason)
        self.assertLessEqual(new.delta, old.delta)

    def test_review_first_ballot_only(self):
        p = dict(day=2, listener=1)
        events = [Ballot(2, i, ((1, j),), None) for i, j in [(1, 4), (2, 2)]]
        self.assertEqual(review(events, [p])[0]["actual"], 4)
        self.assertIsNone(review([], [p])[0]["actual"])

    def test_legacy_policy_is_session_local(self):
        r = Record(variant="A", human=1, requested="villager", seed=1, samples=1, version=PHASE60)
        for _ in range(6):
            r.act(dict(type="step"))
        self.assertNotIn("objections", r._run(r.session.state))
        x = proposal()
        self.assertTrue(x._run(x.session.state)["objections"])
        self.assertEqual(Record.restore(r.export()).export(), r.export())
