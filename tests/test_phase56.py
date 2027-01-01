"""Outcome margins, public counterplay, paired decisions and historical journals."""
from random import Random
from unittest import TestCase

from examples.debate_trial import checkpoint
from momokuri import Claim, Game, Role as R, debate, infer
from momokuri.continuation import Reply, motives
from momokuri.events import Argument
from momokuri.outcome import Preference as P
from momokuri.record import Record, PHASE53
from momokuri.strategy import decide, _Branches, _close
from tests.test_game import B, C, execute


def village():
    g = Game("B", roles=B)
    g.resolve_night(divinations={4: 1})
    return g


def record(version=None):
    return Record(variant="B", seed=0, human=1, requested="villager", samples=2,
                  **({"version": version} if version else {}))


class HorizonTests(TestCase):
    def test_tight_and_win_after_execution(self):
        g = village()
        execute(g, 7)
        g.resolve_night(attack=8, divinations={4: 2})
        execute(g, 0)
        g.resolve_night(attack=6, divinations={4: 3})
        h = infer(g.view(4)).horizon
        self.assertAlmostEqual(h.tight, 1)
        self.assertAlmostEqual(h.slots[2], 1)
        self.assertAlmostEqual(h.rows[3].loss, 1)
        self.assertAlmostEqual(h.rows[1].danger, 0)
        self.assertEqual(h.information(3, 5, R.MEDIUM, 3), 0)
        execute(g, 1)
        g.resolve_night(attack=5, divinations={4: 2})
        h = infer(g.view(4)).horizon
        self.assertAlmostEqual(h.rows[2].win, 1)
        self.assertAlmostEqual(h.rows[3].loss, 1)
        self.assertAlmostEqual(h.slots[1], 1)

    def test_fox_end_is_not_a_village_win(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=3, guards={6: 4}, divinations={4: 2})
        b = infer(g.view(4))
        row = b.horizon.rows[2]
        self.assertGreater(row.loss, 0)
        self.assertAlmostEqual(row.loss, b.execution_risks()[2].fox_win)
        self.assertAlmostEqual(row.win+row.loss, 1)

    def test_no_hunter_can_save_the_reader(self):
        g = village()
        g.claim(5, Claim(R.MEDIUM))
        h = infer(g.view(3)).horizon
        self.assertGreater(h.information(1, 5, R.MEDIUM, 1), 0)
        self.assertEqual(h.information(1, 5, R.MEDIUM, 1, raid=True), 0)
        self.assertEqual(h.information(5, 5, R.MEDIUM, 5), 0)

    def test_raid_uses_public_signals_and_legal_targets(self):
        g = village()
        g.claim(5, Claim(R.MEDIUM))
        g.claim(4, Claim(R.SEER, 1, 1, True))
        reply = Reply.public(g.view(3))
        self.assertEqual(reply, Reply.public(g.view(4)))
        self.assertEqual(reply.raid(1, {3, 4, 5}, Random(0)), 5)
        self.assertEqual(reply.raid(1, {3, 4}, Random(0)), 4)
        self.assertEqual(reply.raid(3, {4, 5}, Random(0)), 4)
        self.assertIsNone(reply.raid(1, {3}, Random(0)))

    def test_counterclaim_requires_a_live_source(self):
        reply = Reply(((5, R.MEDIUM),), ((6, 1, False),))
        self.assertEqual(reply.disputed(1, {4, 5, 6}, B, Random(2)), {6})
        self.assertFalse(reply.disputed(1, {4, 6}, B, Random(2)))

    def test_hypotheses_are_joint_not_independent(self):
        g = village()
        pair = motives(2, Argument("verify", 1, 3), infer(g.view(4)))
        self.assertEqual(pair[0], 0)
        self.assertGreater(pair[1], 0)

    def test_correlated_branches_are_one_deal(self):
        a = [P.WIN, P.WIN, P.LOSS, P.WIN]
        b = [P.WIN, P.WIN, P.LOSS, P.LOSS]
        self.assertTrue(_close(a, b, P.WIN))
        self.assertTrue(_close(_Branches(a+a), _Branches(b+b), P.WIN))

    def test_version_boundary_and_pairing(self):
        g = village()
        g.claim(5, Claim(R.MEDIUM))
        g.open_voting()
        for r in (record(PHASE53), record(), record(PHASE53)):
            d = r._run(decide, g.view(3), seed=2, samples=2)
            if r.version == PHASE53:
                self.assertNotIn("horizon", d.review)
            else:
                h = d.review["horizon"]
                self.assertEqual(d.samples, 2*h["deals"])
                for row in h["rows"]:
                    o = next(o for o in d.ranking if o.target == row["target"])
                    self.assertAlmostEqual(o.win*d.samples, row["normal"]+row["denial"])

    def test_public_intervention(self):
        r = checkpoint("B", 4, samples=2)
        v = r.session._ai_view(1)
        i = next(i for i,a in enumerate(r._run(debate.choices, v)) if a.kind=="verify")
        r.act(dict(type="argue", index=i))
        r.act(dict(type="step"))
        self.assertIn("噛まれ", r.session.game.view().events[-1].text)
        self.assertIsNone(r._run(r.session.state)["review"])
        self.assertEqual(Record.restore(r.export()).export(), r.export())
