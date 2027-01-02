import unittest

from examples.branch_ballot import compare
from momokuri import Claim, Game, Role, converse, understand
from momokuri._forecast import Signals
from momokuri._rally import rally
from momokuri.positions import pledge, positions
from momokuri.record import Record, PHASE40
from momokuri.votes import vote_reasons
from tests.test_dialogue_context import ordinary
from tests.test_game import F, execute


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.old = Record(variant="C", seed=0, human=None, version=PHASE40)

    def test_substitute_does_not_block_rally(self):
        g = Game("B", seed=0)
        g.resolve_night(divinations={6: 0})
        for i, t in [(1, 5), (3, 5), (4, 6)]:
            g.nominate(i, t, f"席{t}を吊りたい。")
        self.assertIsNone(self.old._run(rally, g.view(5)))
        self.assertEqual(rally(g.view(5)).target, 6)

    def test_pack_knowledge_is_reciprocal_but_spy_is_not(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 3})
        g.claim(1, Claim(Role.SEER))
        def read(actor, other):
            return next(r for r in understand(g.view(actor)) if r.other == other)
        row = read(1, 2)
        self.assertEqual((row.suspicion_of_me, row.perceived.village, row.perceived.claim), (1, 0, 0))
        self.assertGreater(row.vote_for_me, 0)
        self.assertLess(read(9, 2).suspicion_of_me, 1)
        self.assertLess(self.old._run(read, 1, 2).suspicion_of_me, 1)

    def test_request_is_not_a_broken_promise(self):
        g = ordinary()
        converse(g, 3, "席4、席2に投票して")
        execute(g, 1)
        events = g.view().events
        self.assertTrue(self.old._run(vote_reasons, events))
        self.assertFalse(vote_reasons(events))

    def test_answer_preserves_vote_until_new_declaration(self):
        g = ordinary()
        converse(g, 3, "席1に投票する")
        converse(g, 4, "席3、理由を教えて")
        converse(g, 3, "席1が怪しい")
        v = g.view(5)
        self.assertTrue(pledge(positions(v.events, 2)[3]))
        self.assertIn(3, Signals.from_view(v).promises)
        self.assertNotIn(3, self.old._run(Signals.from_view, v).promises)
        converse(g, 3, "席2に投票したいです")
        self.assertEqual(positions(g.view().events, 2)[3].nomination, 2)

    def test_human_fox_suspicion_and_intention(self):
        for text, expected, prior in [("席1は狐だと思う", None, 1), ("席1に投票したい", 1, None),
                                      ("席1に投票したい？", None, None)]:
            for legacy, target in [(True, prior), (False, expected)]:
                g = ordinary()
                if legacy:
                    self.old._run(converse, g, 3, text)
                else:
                    converse(g, 3, text)
                self.assertEqual(g.view().events[-1].nomination, target)

    def test_branch_isolation_and_replay(self):
        r = Record(variant="B", seed=41000, human=1, requested="villager", samples=1)
        r.act(dict(type="step"))
        r.act(dict(type="speak", text="席2に投票したい"))
        before = r.export()
        result = compare(r, None, None, 2, discussion=False)
        self.assertEqual(result["changed"], 0)
        self.assertEqual(before, r.export())
        self.assertEqual(Record.restore(before).export(), before)
