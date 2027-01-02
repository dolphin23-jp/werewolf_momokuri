"""Premises, historical contradictions and prospective tests."""
from unittest import TestCase

from momokuri import Claim, Game, Role as R, debate, infer, revision
from momokuri.events import Argument
from momokuri.record import Record, PHASE50
from momokuri.relationships import _checks
from momokuri.strategy import decide
from tests.test_dialogue_context import ordinary
from tests.test_game import B, execute


def engine(**kw):
    return Record(variant="C", seed=0, human=None, samples=2, **kw)


def proposal(readers):
    g = ordinary()
    g.claim(9, Claim(R.SEER, 1, 1, True))
    for i in readers:
        g.claim(i, Claim(R.MEDIUM))
    a = Argument("verify", 1, 5)
    g._say(3, debate.render(g.view(3), a), argument=a)
    return g


class RevisionTests(TestCase):
    def test_reader_cannot_be_replaced_retroactively(self):
        g = proposal([5])
        g.claim(6, Claim(R.MEDIUM))
        self.assertIsNone(revision.invalid(g.view(3), 3))
        g.claim(5, Claim(R.MEDIUM, retract=True))
        g.claim(5, Claim(R.MEDIUM))
        self.assertTrue(revision.invalid(g.view(3), 3))
        self.assertEqual([(b.actor, b.active) for b in revision.trace(g.view(3), 3)],
                         [(9, True), (5, False)])

    def test_redundant_reader(self):
        g = proposal([5, 6])
        g.claim(5, Claim(R.MEDIUM, retract=True))
        self.assertIsNone(revision.invalid(g.view(3), 4))
        g.claim(9, Claim(R.SEER, retract=True))
        self.assertTrue(revision.invalid(g.view(3), 4))

    def test_history_uses_only_listener_information(self):
        g = ordinary()
        g.claim(9, Claim(R.SEER, 1, 1, False))
        self.assertFalse(infer(g.view(4)).story_possible(9))
        self.assertTrue(infer(g.view(3)).story_possible(9))
        g.claim(9, Claim(R.SEER, retract=True))
        r = engine()
        def checks(actor):
            v = g.view(actor)
            return r._run(_checks, v, infer(v)).get(9, ())
        self.assertFalse(checks(3))
        self.assertEqual(checks(4)[0][1], -1)
        self.assertNotIn(9, infer(g.view(4)).credibility())

    def test_promise_and_version(self):
        g = ordinary()
        g.claim(9, Claim(R.SEER, 1, 1, True))
        g.nominate(3, 1, "席1に投票する", trust=9)
        self.assertIsNone(revision.vote_basis(g.view(3), 3, infer(g.view(3))))
        g.claim(9, Claim(R.SEER, retract=True))
        g.open_voting()
        self.assertIn("撤回", engine()._run(decide, g.view(3), samples=1).review["release"])
        self.assertIsNone(engine(version=PHASE50)._run(decide, g.view(3), samples=1).review)

    def test_new_private_fact(self):
        g = ordinary()
        g.claim(9, Claim(R.SEER, 1, 2, False))
        v = g.view(5)
        before = revision.snapshot(v, infer(v))
        execute(g, 2)
        g.resolve_night(attack=3, guards={6: 5}, divinations={4: 6})
        v = g.view(5)
        change = revision.compare(v, before, revision.snapshot(v, infer(v)))
        self.assertGreater(change["claims"][0]["before"], 0)
        self.assertEqual(change["claims"][0]["after"], 0)
        self.assertIn("矛盾", change["claims"][0]["reason"])
        self.assertIn("自分の判定　席2は●", change["facts"])

    def test_actual_switch_and_posterior_mean(self):
        g = Game("B", roles=B)
        g.resolve_night(divinations={4: 1})
        g.claim(6, Claim(R.MEDIUM))
        execute(g, 3)
        v = g.view(4)
        r = Record(variant="B", seed=0, human=None, samples=2)
        d = r._run(decide, v, samples=2, seed=0)
        exp = d.review["experiment"]
        self.assertEqual((d.criterion, exp["original"], d.target), ("test_story", 8, 6))
        belief = r._run(infer, v)
        for a in exp["alternatives"]:
            self.assertNotEqual(a["target"], 1)
            p = belief.probability({a["target"]: R.WOLF})
            self.assertAlmostEqual(p*a["black"]+(1-p)*a["white"], a["prior"])

    def test_accepted_order_on_already_known_wolf(self):
        from momokuri import Dialogue, DialogueKind as K, converse
        g = ordinary()
        g.claim(4, Claim(R.SEER))
        converse(g, 8, Dialogue(K.DIVINE, 4, 1))
        converse(g, 4, Dialogue(K.AGREE, 8, 1, 2))
        execute(g, 3)
        d = engine()._run(decide, g.view(4), samples=1)
        self.assertNotEqual(d.target, 1)
        self.assertIn("判定済み", d.review["release"])

    def test_paired_replay(self):
        from examples.revision_trial import checkpoint, branch
        r = checkpoint()
        cost, neutral = branch(r, False)
        spent, changed = branch(r, True)
        self.assertEqual(cost, spent)
        self.assertNotIn("見直す", neutral.text)
        self.assertIn("#8の前提を見直す", changed.text)
        self.assertEqual(changed.actor, r.session.game.view().events[-1].actor)

    def test_alternative_has_its_own_evidence(self):
        from examples.revision_trial import checkpoint
        r = checkpoint("B")
        g = r.session.game
        old = g.view().events[-1]
        r.act(dict(type="claim", role="seer", retract=True))
        r.act(dict(type="step"))
        new = g.view().events[-1]
        self.assertEqual(new.actor, old.actor)
        self.assertEqual(new.argument.target, old.argument.alternative)
        self.assertEqual(new.argument.reply_to, 5)
        self.assertEqual({b.actor for b in revision.trace(g.view(1), 7) if b.role is R.SEER}, {8})
