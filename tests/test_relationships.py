"""Phase 39/40. Trust is a listener's estimate, never an oracle for role inference."""
import json
import unittest

from momokuri import (Claim, Dialogue, DialogueKind as K, Game, Role as R,
                      converse, decide, infer, propose_dialogue, understand)
from momokuri._forecast import Signals
from momokuri.positions import pledge
from momokuri.record import Record, FORMAT, PHASE38
from momokuri.relationships import recommendations
from momokuri.version import integrated
from tests.test_dialogue import opening
from tests.test_game import B, C, F, execute, swap
from tests.test_dialogue_context import ordinary


def read(game, actor, other):
    return next(r for r in understand(game.view(actor)) if r.other == other)


class ListenerTests(unittest.TestCase):
    def test_no_reveal_no_bootstrapping(self):
        g = ordinary()
        with self.assertRaises(ValueError):
            understand(g.view())
        row = read(g, 3, 5)
        self.assertIsNone(row.trust.claim)
        self.assertIsNone(row.trust.cooperation)
        self.assertEqual(row.trust.weight(), 0)
        self.assertEqual(row.trust.evidence, ())
        execute(g, 1)
        with self.assertRaises(ValueError):
            understand(g.view(1))
        g.resolve_night(attack=7, guards={6: 4}, divinations={4: 2})
        execute(g, 2)
        with self.assertRaises(ValueError):
            understand(g.view(3))

    def test_private_evidence_changes_my_read_but_not_their_view_of_me(self):
        rows = []
        for roles in (C, swap(C, 1, 5)):
            g = Game("C", roles=roles)
            g.resolve_night(divinations={4: 1})
            g.claim(3, Claim(R.SEER, 1, 1, True))
            rows.append(read(g, 4, 3))
        self.assertGreater(rows[0].trust.candor, .5)
        self.assertLess(rows[1].trust.candor, .5)
        self.assertEqual(rows[0].perceived, rows[1].perceived)
        self.assertEqual(rows[0].likely_vote, rows[1].likely_vote)
        self.assertEqual(rows[0].vote_for_me, rows[1].vote_for_me)

    def test_hidden_cards_whispers_and_sealed_votes_cannot_move_the_model(self):
        rows = []
        for roles, attack in ((F, 3), (swap(F, 2, 6), 7)):
            g = Game("F", roles=roles)
            g.whisper(1, f"席{attack}を襲おう")
            g.resolve_night(divinations={4: attack})
            g.nominate(3, 1, "席1に投票する")
            g.vote(1, attack)
            rows.append(understand(g.view(5)))
        self.assertEqual(*rows)

    def test_disagreement_counts_as_responsiveness_not_allegiance(self):
        g = ordinary()
        converse(g, 3, Dialogue(K.VOTE, 5, 1))
        converse(g, 5, Dialogue(K.DISSENT, 3, 1, 1))
        self.assertGreater(read(g, 3, 5).trust.cooperation, .5)
        self.assertIsNone(read(g, 6, 5).trust.cooperation)
        self.assertGreater(read(g, 5, 3).perceived.cooperation, .5)
        self.assertFalse(read(g, 3, 5).committed)
        before = read(g, 3, 5).trust.cooperation
        converse(g, 3, Dialogue(K.VOTE, 5, 1))
        converse(g, 5, Dialogue(K.DISSENT, 3, 1, 3))
        self.assertEqual(before, read(g, 3, 5).trust.cooperation)

    def test_only_opened_first_ballots_score_and_tentative_signals_are_distinct(self):
        g = ordinary()
        g.nominate(3, 7, "席7が気になる。")
        tentative = read(g, 5, 3)
        self.assertFalse(tentative.committed)
        g.nominate(3, 7, "席7に投票する。")
        self.assertGreater(read(g, 5, 3).vote_share, tentative.vote_share)
        g.nominate(6, 7, "席7かな。")
        converse(g, 8, Dialogue(K.FOLLOW, 3, 7))
        for i in sorted(g.alive):
            g.vote(i, 7 if i != 7 else 1)
        self.assertGreater(read(g, 5, 3).trust.consistency, .5)
        self.assertGreater(read(g, 5, 3).trust.leadership, .5)
        self.assertIsNone(read(g, 5, 6).trust.consistency)
        self.assertIsNone(read(g, 5, 6).trust.leadership)

    def test_inconsistent_pledge_is_a_bounded_signal_not_an_exclusion(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        g.nominate(3, 8, "席8に投票する。")
        execute(g, 7)
        g.resolve_night(attack=6, divinations={4: 8})
        g.nominate(3, 8, "席8に投票する。")
        v = g.view(5)
        before = infer(v)
        r = read(g, 5, 3)
        self.assertLess(r.trust.consistency, .5)
        self.assertIn("不一致", r.trust.evidence[-1])
        self.assertAlmostEqual(recommendations([r]*20)[8], -.12)
        d = decide(v, samples=1)
        self.assertTrue(any(a.code == "social" and a.delta < 0 for a in d.adjustments))
        self.assertEqual(d.rosters, before.count)
        self.assertEqual(infer(v).wolf_pairs(), before.wolf_pairs())
        self.assertEqual(decide(g.view(4), samples=1).target, 1)


class IntegrationTests(unittest.TestCase):
    def test_old_and_new_agreement_against_a_publicly_known_fox(self):
        g = opening()
        g.nominate(3, 1, "席1かな")
        converse(g, 6, "席3、席1に投票して")
        v = g.view(3)
        for version, expected in ((PHASE38, K.AGREE), (FORMAT, K.DISSENT), (PHASE38, K.AGREE)):
            r = Record(variant="A", human=None, seed=3, version=version)
            self.assertEqual(r._run(propose_dialogue, v).kind, expected)
            self.assertEqual(r._run(integrated.get), version == FORMAT)
            self.assertEqual(3 in r._run(Signals.from_view, v).tentative, version == FORMAT)
        self.assertEqual(decide(v, samples=1).target, 0)

    def test_accepted_night_order_is_in_the_decision_and_cannot_outlive_its_target(self):
        for victim in (3, 5):
            g = ordinary()
            g.claim(6, Claim(R.HUNTER))
            converse(g, 8, Dialogue(K.GUARD, 6, 3))
            converse(g, 6, Dialogue(K.AGREE, 8, 3, 2))
            self.assertFalse(pledge(g.view().events[-1]))
            execute(g, victim)
            d = decide(g.view(6), samples=1)
            if victim == 3:
                self.assertNotEqual(d.criterion, "agreement")
                self.assertNotEqual(d.target, 3)
            else:
                self.assertEqual((d.criterion, d.target), ("agreement", 3))

    def test_social_snapshots_stay_out_of_live_state_and_journal(self):
        r = Record(variant="B", human=None, seed=38001, samples=1)
        while not any(d.get("social") for d in r.session._decisions):
            r.act({"type": "step"})
        self.assertIsNone(r.session.state()["review"])
        self.assertNotIn("perceived", json.dumps(r.export()))
        while not r.session.game.outcome:
            r.act({"type": "step"})
        state = r.session.state()
        self.assertTrue(any("social" in d for d in state["review"]["decisions"]))
        self.assertIsNone(r.frame(1)["review"])
        restored = Record.restore(json.loads(json.dumps(r.export())))
        self.assertEqual(state, restored.session.state())
