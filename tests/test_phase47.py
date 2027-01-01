from dataclasses import replace
import unittest

from momokuri import Claim, Role as R, infer
from momokuri import debate
from momokuri.events import Argument, Speech
from momokuri.positions import ledger
from momokuri.record import PHASE43, Record
from tests.test_dialogue_context import ordinary
from tests.test_game import execute


def opening():
    g = ordinary()
    g.claim(4, Claim(R.SEER, 1, 1, True))
    g.claim(9, Claim(R.SEER, 1, 1, False))
    g.claim(5, Claim(R.MEDIUM))
    return g


class DebateTests(unittest.TestCase):
    def test_public_issue_same_for_pack_and_villager(self):
        g = opening()
        self.assertEqual(debate.issue(g.view(1)), debate.issue(g.view(3)))
        self.assertEqual(debate.public(g.view(1)), debate.public(g.view(4)))
        self.assertIn(1, debate.issue(g.view(3)))
        self.assertNotIn(0, debate.issue(g.view(3)))

    def test_uncertainty_and_order_legality(self):
        g = opening()
        v = g.view(4)
        board = debate.routes(v, infer(v))
        self.assertEqual(board[1].reading, 0)  # already examined by this observer
        self.assertEqual(board[5].reading, 0)  # only claimed medium removed
        v = g.view(3)
        board = debate.routes(v, infer(v))
        self.assertGreater(board[1].reading, 0)
        for t, route in board.items():
            if route.probe is not None:
                self.assertNotIn(route.probe, (route.witness, t, 1))
                self.assertNotEqual(t, route.witness)
        g.claim(5, Claim(R.MEDIUM, retract=True))
        self.assertNotIn("verify", {a.kind for a in debate.choices(g.view(3))})

    def test_compare_without_conflicting_reports(self):
        g = ordinary()
        g.claim(4, Claim(R.SEER, 1, 3, False))
        g.nominate(3, 8, "席8に投票したい。")
        v = replace(g.view(6), participant=3)
        self.assertEqual(debate.issue(v)[0], 8)
        self.assertIn("inspect", {a.kind for a in debate.choices(v)})
        self.assertEqual(debate.turn(v).kind, "question")

    def test_discussion_not_a_pledge_and_no_repetition_bonus(self):
        g = opening()
        a = Argument("preserve", 1, 5)
        def hear():
            g._say(6, debate.render(g.view(6), a), argument=a)
            v = g.view(3)
            return debate.adjustment(v, infer(v))
        first = hear()
        self.assertGreater(first[1], 0)
        self.assertEqual(hear(), first)
        self.assertFalse(ledger(g.view().events, 2).votes)

    def test_night_plan_contingent_on_execution(self):
        for match in (False, True):
            g = ordinary()
            g.claim(4, Claim(R.SEER, 1, 1, True))
            a = Argument("inspect", 1, 5, probe=3, witness=4)
            g._say(6, debate.render(g.view(6), a), argument=a)
            execute(g, 1 if match else 2)
            v = g.view(4)
            self.assertEqual(3 in debate.night_adjustment(v, infer(v)), match)

    def test_only_public_follow_up(self):
        g = opening()
        a = Argument("verify", 1, 5)
        g._say(3, debate.render(g.view(3), a), argument=a)
        execute(g, 1)
        g.resolve_night(attack=3, guards={6: 5}, divinations={4: 2})
        self.assertIsNone(debate.retrospective(g.view(5)))
        g.claim(5, Claim(R.MEDIUM, 2, 1, True))
        self.assertIn("席9", debate.retrospective(g.view(4)))

    def test_replay_questions_and_different_replies(self):
        r = Record(variant="C", seed=0, requested="villager", human=1)
        r.act({"type": "step"})
        r.act({"type": "speak", "text": "席2に投票する"})
        for _ in range(10):
            r.act({"type": "step"})
            last = r.session.game.view().events[-1]
            if isinstance(last, Speech) and last.argument:
                break
        self.assertEqual(last.argument, Argument("question", 2, 5))
        before = r.export()
        with self.assertRaises(ValueError):
            r.act({"type": "argue", "index": 55})
        self.assertEqual(before, r.export())
        options = debate.choices(r.session._ai_view(1))
        answers = []
        for kind in ("inspect", "verify"):
            branch = Record.restore(before)
            branch.act({"type": "argue", "index": next(i for i, a in enumerate(options) if a.kind == kind)})
            branch.act({"type": "step"})
            events = branch.session.game.view().events
            reply = events[-1]
            self.assertIsNotNone(reply.argument.reply_to)
            answers.append(reply.text)
            self.assertEqual(Record.restore(branch.export()).export(), branch.export())
        self.assertNotEqual(*answers)
        self.assertIn("霊能", answers[1])

    def test_legacy_no_new_command(self):
        r = Record(variant="C", seed=0, requested="villager", human=1, version=PHASE43)
        r.act({"type": "step"})
        self.assertNotIn("arguments", r._run(r.session.state))
        with self.assertRaises(ValueError):
            r.act({"type": "argue", "index": 0})
