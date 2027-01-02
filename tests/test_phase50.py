import unittest
from copy import deepcopy
from dataclasses import replace

from examples.debate_trial import checkpoint
from examples.judgment_trial import speaker_trial
from momokuri import Claim, Role as R, debate, infer, judgment
from momokuri.events import Argument
from momokuri.record import Record, PHASE47
from tests.test_phase47 import opening


class JudgmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start = checkpoint()
        cls.options = cls.start._run(debate.choices, cls.start.session._ai_view(1))

    def test_controlled_attribution(self):
        i = next(i for i, a in enumerate(self.options) if a.kind == "inspect")
        rows = list(speaker_trial(self.start, i, 6, [1, 5]))
        self.assertNotEqual(rows[0]["interest"], rows[1]["interest"])
        self.assertEqual({r["status"] for r in rows}, {"保留"})
        self.assertEqual({r["delta"] for r in rows}, {0})
        self.assertIn("どちら", rows[0]["reason"])

    def test_assessment_rechecked_after_retraction(self):
        g = opening()
        a = Argument("preserve", 1, 5)
        g._say(6, debate.render(g.view(6), a), argument=a)
        def hear():
            v = g.view(3)
            b = infer(v)
            return judgment.evaluate(v, b, debate.routes(v, b), debate._turns(v))[0]
        self.assertEqual(hear().status, "支持")
        g.claim(5, Claim(R.MEDIUM, retract=True))
        self.assertEqual(hear().status, "失効")
        g.claim(5, Claim(R.MEDIUM))
        self.assertEqual(hear().delta, 0)

    def test_interest_does_not_override_strong_evidence(self):
        g = opening()
        a = Argument("preserve", 1, 5)
        g._say(5, debate.render(g.view(5), a), argument=a)
        v = g.view(3)
        b = infer(v)
        board = debate.routes(v, b)
        n, e = debate._turns(v)[0]
        row = judgment.assess(v, b, board, n, e)
        self.assertIn("自己防衛", row.intent)
        self.assertGreater(row.delta, 0)
        self.assertEqual(judgment.priorities([row, row]), {1: row.delta})

    def test_marginal_claim_needs_independent_support(self):
        g = opening()
        a = Argument("preserve", 1, 5)
        g._say(5, debate.render(g.view(5), a), argument=a)
        v = g.view(3)
        b = infer(v)
        board = debate.routes(v, b)
        # Isolate a small benefit while holding the other components fixed.
        board[5] = replace(board[1], target=5, loss=board[1].loss+.05)
        n, e = debate._turns(v)[0]
        self.assertEqual(judgment.assess(v, b, board, n, e).status, "保留")
        self.assertEqual(judgment.assess(v, b, board, n, replace(e, actor=6)).status, "支持")

    def test_same_evidence_different_information(self):
        i = next(i for i, a in enumerate(self.options) if a.kind == "verify")
        neutral = next(speaker_trial(self.start, i, 6, [1]))
        informed = next(speaker_trial(self.start, i, 7, [1]))
        self.assertEqual((neutral["status"], informed["status"]), ("支持", "保留"))

    def test_objection_not_an_endorsement_or_private_leak(self):
        r = deepcopy(self.start)
        i = next(i for i, a in enumerate(self.options) if a.kind == "inspect")
        r.act(dict(type="argue", index=i))
        r.act(dict(type="step"))
        g = r.session.game
        e = g.view().events[-1]
        self.assertEqual(e.argument.kind, "challenge")
        self.assertIn("どちらを吊っても", e.text)
        self.assertIsNone(e.nomination)
        self.assertIsNone(r._run(r.session.state)["review"])
        self.assertEqual(Record.restore(r.export()).export(), r.export())

    def test_old_journal_has_no_intervention(self):
        old = Record(variant="C", seed=0, human=1, requested="villager", version=PHASE47)
        for cmd in self.start.export()["actions"]:
            old.act(cmd)
        old.act(dict(type="argue", index=0))
        old.act(dict(type="step"))
        self.assertNotEqual(old.session.game.view().events[-1].argument.kind, "challenge")
        self.assertEqual(Record.restore(old.export()).export(), old.export())

    def test_real_weak_case_has_different_incentives(self):
        r = checkpoint("B", 4)
        rows = list(speaker_trial(r, 2, 4, [1, 2, 9]))
        self.assertEqual([row["status"] for row in rows], ["支持", "保留", "保留"])
        self.assertIn("自分", rows[1]["interest"])
        self.assertIn("同じ役", rows[2]["interest"])

    def test_retracted_and_renewed_inspection_is_not_evidence(self):
        g = opening()
        a = Argument("inspect", 1, 4, probe=3, witness=4)
        g._say(6, debate.render(g.view(6), a), argument=a)
        g.claim(4, Claim(R.MEDIUM))
        g.claim(4, Claim(R.SEER))
        v = g.view(3)
        b = infer(v)
        row = judgment.evaluate(v, b, debate.routes(v, b), debate._turns(v))[0]
        self.assertEqual(row.status, "失効")
