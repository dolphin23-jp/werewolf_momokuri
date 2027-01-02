import unittest
from copy import deepcopy

from examples.check_coordination import check
from momokuri import Claim, Dialogue, DialogueKind as K, Role, converse
from momokuri._forecast import Signals
from momokuri._hunt import shared_attack
from momokuri.positions import ledger, positions
from momokuri.record import FORMAT, PHASE41, Record
from momokuri.votes import vote_reasons
from tests.test_dialogue_context import ordinary
from tests.test_game import execute


class CoordinationTests(unittest.TestCase):
    def test_request_replacement_and_withdrawal(self):
        g = ordinary()
        converse(g, 3, "席1に投票する")
        converse(g, 3, "席4、席2に投票して")
        self.assertEqual(positions(g.view().events, 2)[3].nomination, 1)
        converse(g, 3, "席2に投票する")
        converse(g, 3, "投票宣言を撤回します")
        book = ledger(g.view().events, 2)
        self.assertEqual(book.changes, ((1, 3), (3, 4)))
        self.assertEqual(book.requests, (2,))
        self.assertNotIn(3, book.positions())
        self.assertNotIn(3, Signals.from_view(g.view(5)).promises)
        with self.assertRaises(ValueError):
            converse(g, 3, "投票宣言を撤回します")
        execute(g, 1)
        self.assertFalse(vote_reasons(g.view().events))

    def test_equal_history_in_another_game(self):
        g = ordinary()
        converse(g, 3, "席2に投票する")
        execute(g, 1)
        events = g.view().events
        ledger(events, 2)
        self.assertEqual(vote_reasons(deepcopy(events))[0].actor, 3)

    def test_accepted_night_request_expires_on_claim_retraction(self):
        g = ordinary()
        g.claim(4, Claim(Role.SEER))
        converse(g, 3, Dialogue(K.DIVINE, 4, 2))
        converse(g, 4, Dialogue(K.AGREE, 3, 2, 2))
        signals = Signals.from_view(g.view(5))
        self.assertEqual(signals.orders, ((4, Role.SEER, 2),))
        self.assertEqual(signals.orders, Signals.from_view(g.view(1)).orders)
        g.claim(4, Claim(Role.SEER, retract=True))
        self.assertFalse(Signals.from_view(g.view(5)).orders)
        self.assertEqual(ledger(g.view().events, 2).changes, ((3, 4),))

    def test_interleaved_journals(self):
        for version in (FORMAT, PHASE41, FORMAT):
            r = Record(variant="B", seed=41000, human=1, requested="villager", samples=1, version=version)
            r.act(dict(type="step"))
            for text in ("席2に投票する", "投票宣言を撤回します"):
                r.act(dict(type="speak", text=text))
            restored = Record.restore(r.export())
            state = restored._run(restored.session.state)
            self.assertEqual("commitments" in state, version == FORMAT)
            self.assertEqual(state, r._run(r.session.state))
            self.assertIsNone(state["review"])

    def test_attack_only_uses_top_two(self):
        self.assertEqual(shared_attack({1: [3, 4, 6], 2: [4, 5, 6]}, 0, 3), 4)

    def test_audit_checkpoint(self):
        for retract, target in ((False, 2), (True, 0)):
            predicted, ballot = check(FORMAT, retract, trials=16)
            self.assertEqual(ballot.executed, target)
            self.assertEqual(predicted, {target: 16})
