"""Challenge responses, ballot chronology and cross-day continuation."""
from dataclasses import replace
from random import Random
import unittest

from examples.continuation_trial import start
from momokuri import Claim, Dialogue, DialogueKind as K, Role as R, converse, debate, infer, judgment
from momokuri.continuation import Reply
from momokuri.deliberation import challenged, dispute, latest, outcomes, reconsidered, tests
from momokuri.dialogue import propose_dialogue
from momokuri.events import Argument, ReasonKind, VoteReason
from momokuri.record import PHASE56, Record
from momokuri.relationships import understand
from momokuri.strategy import decide
from momokuri.votes import intervention
from tests.test_dialogue_context import ordinary
from tests.test_game import execute
from tests.test_phase47 import opening


def engine(version=None):
    return Record(variant="C", seed=0, human=1, **({"version": version} if version else {}))


def case():
    g = opening()
    a = Argument("verify", 1, 5)
    g._say(3, debate.render(g.view(3), a), argument=a)
    return g


class DeliberationTests(unittest.TestCase):
    def test_why_without_pledge(self):
        g = case()
        r = engine()
        converse(g, 6, Dialogue(K.WHY, 3))
        msg = r._run(propose_dialogue, g.view(3))
        self.assertEqual(msg.kind, K.ANSWER)
        r._run(converse, g, 3, msg)
        e = g.view().events[-1]
        self.assertIn("#4", e.text)
        self.assertIsNone(e.nomination)

    def test_participant_can_defend_or_withdraw(self):
        r, i = start("B")
        r.act(dict(type="argue", index=i))
        r.act(dict(type="step"))
        v = r.session._ai_view(1)
        n, e = challenged(v)
        self.assertEqual(e.actor, 1)
        options = r._run(debate.choices, v)
        self.assertTrue(any(a.kind == "defend" for a in options))
        for kind in ("defend", "concede"):
            branch = Record.restore(r.export())
            branch.act(dict(type="argue", index=next(j for j,a in enumerate(options) if a.kind == kind)))
            board = branch.session.game.view(4)
            live = latest(board.events, board.day)
            self.assertEqual(1 in live, kind == "defend")
            rows = branch._run(judgment.evaluate, board, infer(board),
                               branch._run(debate.routes, board, infer(board)), debate._turns(board))
            row, = [x for x in rows if x.speaker == 1]
            if kind == "concede":
                self.assertEqual((row.status, row.delta), ("撤回", 0))
            else:
                self.assertEqual(row.number, n)
            self.assertEqual(Record.restore(branch.export()).export(), branch.export())

    def test_only_intervening_new_evidence(self):
        g = ordinary()
        g.nominate(3, 2, "席2に投票する")
        g.claim(4, Claim(R.SEER, 1, 1, True))
        execute(g, 1)
        v = g.view(6)
        reason = VoteReason(ReasonKind.MISMATCH, 2, 1, 3, 1, 2)
        self.assertIn("席4", intervention(reason, v.events))
        a, b = [i for i,e in enumerate(v.events) if getattr(e, "actor", None) in (3, 4)]
        events = list(v.events)
        events[a], events[b] = events[b], events[a]
        self.assertIsNone(intervention(reason, events))
        late = list(v.events)
        late.append(late.pop(b))
        self.assertIsNone(intervention(reason, late))
        for version, expected in ((PHASE56, False), (None, True), (PHASE56, False)):
            rows = engine(version)._run(understand, v)
            trust = next(row.trust for row in rows if row.other == 3)
            self.assertEqual(trust.consistency is None, expected)

    def test_link_only_when_execution_matches(self):
        g = case()
        execute(g, 2)
        self.assertFalse(list(tests(g.view(6), 2)))
        g = case()
        execute(g, 1)
        self.assertEqual(list(tests(g.view(6), 2))[0]["readers"], [5])
        g.resolve_night(attack=3, guards={6: 5}, divinations={4: 2})
        g.claim(5, Claim(R.MEDIUM, 2, 1, True))
        v = g.view(6)
        self.assertEqual(dispute(v), (5, 9))
        self.assertEqual(engine()._run(debate.issue, v), (5, 9))
        old = list(reconsidered(v, infer(v)))[0]
        self.assertEqual((old["speaker"], old["vote"]), (3, 1))
        g.claim(5, Claim(R.MEDIUM, retract=True))
        g.claim(5, Claim(R.MEDIUM, 2, 1, True))
        self.assertIsNone(dispute(g.view(6)))

    def test_reader_loss_is_not_a_result(self):
        g = case()
        execute(g, 1)
        g.resolve_night(attack=5, guards={6: 3}, divinations={4: 2})
        result, = outcomes(g.view(6))
        self.assertFalse(result["replies"])
        self.assertIn("照合できない", result["text"])

    def test_paired_guard_and_attack_policies(self):
        g = case()
        execute(g, 1)
        for actor in (2, 6):
            v = g.view(actor)
            d = engine()._run(decide, v, samples=1)
            self.assertIn("night_plan", d.review)
            log = d.review["night_plan"]
            self.assertEqual(log["watched"], [5])
            for row in log["rows"]:
                option = next(o for o in d.ranking if o.target == row["target"])
                self.assertAlmostEqual(row["normal"]+row["denial"], option.win*d.samples)
            self.assertNotIn("night_plan", engine(PHASE56)._run(decide, v, samples=1).review or {})

    def test_preserving_the_denied_reader_is_not_a_fallback(self):
        from momokuri.deliberation import backup, fallback_margin
        from momokuri.debate import Route
        g = ordinary()
        g.claim(9, Claim(R.SEER))
        a = Argument("inspect", 5, 9, probe=3, witness=9)
        g._say(7, debate.render(g.view(7), a), argument=a)
        self.assertIsNone(engine()._run(backup, g.view(7), 2, a))
        t = Route(5, None, None, .1, .1, 0, 0, 0)
        board = {5: t, 9: replace(t, target=9, loss=.4)}
        self.assertLess(fallback_margin(g.view(7), a, board), 0)

    def test_bypass_uses_no_private_orders(self):
        direct = Reply(((4,R.SEER),(5,R.MEDIUM)), (), deny=True, watched=(5,))
        counter = replace(direct, counter=True)
        self.assertEqual(direct.raid(1, {3,4,5}, Random(0)), 5)
        self.assertEqual(counter.raid(1, {3,4,5}, Random(0)), 4)
        self.assertEqual(counter.raid(1, {5}, Random(0)), 5)
