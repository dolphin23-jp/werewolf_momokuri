"""Phase 22–29 regressions. Reach decisions via legal, seat-local views."""
from dataclasses import replace
import json
import unittest

from momokuri import (Claim, Game, Role as R, Tactic, decide, infer,
                      propose_claim, propose_plan)
from momokuri._forecast import Forecast
from momokuri._hunt import failed_targets, joint_attack
from momokuri._rally import accepted_request, rally
from momokuri.ballot import remember
from momokuri.dialogue import _audience
from momokuri.record import FORMAT, PHASE21, PHASE29, Record
from momokuri.strategy import Decision, Move, Option
from momokuri.version import advanced
from tests.test_game import A, B, C, F, execute, swap


def danger():
    g = Game("B", roles=swap(B, 0, 3))
    g.resolve_night(divinations={4: 7})
    g.nominate(4, 1, "席1が気になる。")
    g.nominate(6, 7, "席7に投票したい。")
    g.nominate(5, 1, "席1に入れたい。")
    return g


class TeamTests(unittest.TestCase):
    def test_independent_support_is_shared_but_votes_are_secret(self):
        g = danger()
        self.assertEqual(rally(g.view(1)), rally(g.view(2)))
        self.assertIsNone(rally(g.view(6)))
        p = propose_plan(g.view(1))
        self.assertEqual((p.target, p.tactic), (7, Tactic.RALLY))
        self.assertIn("席6", p.text)
        self.assertNotIn("仲間", p.text)
        before = g.view(2)
        g.vote(6, 1)
        self.assertEqual(before, g.view(2))
        for i in (1, 2):
            d = decide(g.view(i), samples=1)
            self.assertEqual((d.target, d.criterion), (7, "rally"))
            self.assertNotIn("仲間", d.memory.account)
        self.assertIsNone(g.view(4).own_vote)

    def test_human_partner_is_not_an_automatic_second_vote(self):
        from momokuri import Dialogue, DialogueKind as K, converse

        g = danger()
        view = lambda: replace(g.view(2), participant=1)
        self.assertIsNone(rally(view()))
        converse(g, 1, Dialogue(K.VOTE, 2, 8))
        converse(g, 2, Dialogue(K.AGREE, 1, 8, 4))
        self.assertTrue(accepted_request(view(), 8))
        self.assertIsNone(rally(view()))
        self.assertIsNone(propose_plan(view()))
        g.vote(1, 7)  # The sealed order must not change the public agreement.
        decision = decide(view(), samples=1)
        self.assertEqual((decision.target, decision.criterion), (8, "partner"))
        self.assertNotIn("仲間", decision.memory.account)
        g.claim(2, Claim(R.SEER, 1, 8, False))
        self.assertFalse(accepted_request(view(), 8))

    def test_seer_cover_keeps_an_accepted_vote_possible(self):
        from momokuri import Dialogue, DialogueKind as K, converse

        g = Game("B", roles=swap(B, 0, 3))
        g.whisper(1, "占いを頼む", fake_seer=2)
        g.resolve_night(divinations={4: 7})
        converse(g, 1, Dialogue(K.VOTE, 2, 8))
        converse(g, 2, Dialogue(K.AGREE, 1, 8, 1))
        view = replace(g.view(2), participant=1)
        for seed in range(8):
            claim = propose_claim(view, seed=seed)
            self.assertEqual(claim.role, R.SEER)
            self.assertEqual(claim.is_wolf, claim.target == 8)

    def test_human_can_back_a_rescue_publicly(self):
        g = danger()
        g.nominate(1, 7, "席7に入れたい。")
        self.assertEqual(rally(replace(g.view(2), participant=1)).target, 7)
        g.nominate(1, 8, "席8に入れたい。")
        self.assertIsNone(rally(replace(g.view(2), participant=1)))

    def test_whites_bus_runoff_and_known_fox_override_coordination(self):
        g = danger()
        g.claim(2, Claim(R.SEER, 1, 7, False))
        self.assertIsNone(rally(g.view(1)))
        g = danger()
        g.nominate(2, 1, "席1を吊りたい。")
        self.assertIsNone(rally(g.view(2)))
        g = danger()
        for i in sorted(g.alive):
            g.vote(i, i % 9 + 1)
        self.assertEqual(g.round, 2)
        self.assertIsNone(rally(g.view(1)))
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 8})
        for i, t in [(3, 1), (4, 1), (5, 7)]:
            g.nominate(i, t, "候補")
        self.assertIsNone(rally(g.view(1)))

    def test_changed_public_proposal_requires_a_fresh_voice(self):
        g = danger()
        g.nominate(1, 5, "席5が気になる。")
        self.assertIsNone(propose_plan(g.view(1)))
        g.nominate(8, 7, "席7を吊りたい。")
        p = propose_plan(g.view(1))
        self.assertIn("さっきは席5", p.text)
        g.nominate(1, p.target, p.text)
        g.nominate(9, 1, "まだ席1を疑う。")
        self.assertIsNone(propose_plan(g.view(1)))

    def test_counterclaim_diary_only_describes_legal_nights(self):
        g = Game("C", roles=C)
        g.whisper(1, "両潜伏")
        g.resolve_night(divinations={4: 1})
        g.claim(4, Claim(R.SEER, 1, 1, True))
        claim = next(c for seed in range(100) if (c := propose_claim(g.view(1), seed=seed)))
        self.assertEqual(claim, Claim(R.HUNTER))
        g.claim(1, claim)
        self.assertIsNone(propose_claim(g.view(1)))
        execute(g, 3)
        g.resolve_night(attack=4, guards={6: 4}, divinations={4: 2})
        report = propose_claim(g.view(1))
        self.assertEqual(report, Claim(R.HUNTER, 2, 4))
        g.claim(1, report)
        self.assertIsNone(propose_claim(g.view(1)))
        self.assertGreater(infer(g.view()).credibility()[1], 0)
        g = danger()
        self.assertFalse(any((c := propose_claim(g.view(1), seed=i)) and c.role is R.HUNTER
                             for i in range(5)))

    def test_cover_explains_a_white_as_a_possible_helper(self):
        g = danger()
        g.claim(2, Claim(R.SEER, 1, 7, False))
        note = remember(g.view(2), 7, 'win', (), None, None)
        self.assertIn("○", note.account)
        self.assertIn("狂人", note.account)
        self.assertNotIn("狼を狙", note.account)
        self.assertTrue(note.cover)

    def test_spy_keeps_decisive_vote_and_can_depart_later(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 8})
        execute(g, 3)
        d = decide(g.view(9), samples=1)
        self.assertIsNone(d.target)
        self.assertIn("stay", {a.code for a in d.adjustments})
        self.assertEqual({o.target for o in d.ranking}, {None, 9})
        g.resolve_night(attack=5, divinations={4: 7}, guards={6: 4, 7: 4})
        execute(g, 4)
        self.assertEqual(decide(g.view(9), samples=4).target, 9)

    def test_attack_memory_cannot_see_guard_actions(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        execute(g, 3)
        g.resolve_night(attack=4, divinations={4: 2}, guards={6: 4})
        self.assertEqual(failed_targets(g.view(2)), {4: 1})
        self.assertFalse(failed_targets(g.view(6)))
        self.assertFalse(failed_targets(g.view()))
        execute(g, 9)
        d = decide(g.view(2), samples=1)
        self.assertTrue(any(a.target == 4 and "死体なし" in a.reason for a in d.adjustments))
        g.resolve_night(attack=6, divinations={4: 7}, guards={6: 4})
        self.assertFalse(failed_targets(g.view(2)))

    def test_two_wolves_select_by_bids_instead_of_seat_order(self):
        def offer(first, chance):
            row = (Option(first, chance, 0, 0, 1-chance, 0, 0),
                   Option(7, .25, 0, 0, .75, 0, 0))
            return Decision(Move.ATTACK, row, 4, 1, 'win')
        a, b = offer(4, .5), offer(5, 1)
        for bids in ({1: a, 2: b}, {1: b, 2: a}):
            self.assertEqual(joint_attack(bids, 0, 2), 5)


class ForecastTests(unittest.TestCase):
    def test_only_surviving_seer_publishes_in_simulated_dawn(self):
        for roles, expected in ((C, {1}), (swap(C, 0, 4), set())):
            g = Game("C", roles=roles)
            sim = Forecast(g.view(roles.index(R.SEER)), roles, 0)
            sim.night(roles.index(R.SEER), 1)
            self.assertEqual(sim.new_black, expected)
            self.assertFalse(g.reports)

    def test_questions_rotate_with_seed_and_ignore_hidden_cards(self):
        g = danger()
        seats = {3, 7, 8, 9}
        v = g.view(4)
        order = lambda s: _audience(v, seats, s)
        self.assertGreater(len({order(i)[0] for i in range(32)}), 2)
        self.assertEqual(order(42), _audience(replace(v, private=(), known_roles=()), seats, 42))

    def test_marginal_memo_is_local_to_the_posterior(self):
        g = danger()
        before = infer(g.view())
        before.probability({3: R.WOLF})
        after = infer(g.view(3))
        for i in range(10):
            for role in R:
                self.assertEqual(after.distribution(i)[role], after._mass(after._index.mask(i, role)))
        self.assertNotEqual(before.probability({3: R.WOLF}), after.probability({3: R.WOLF}))

    def test_versions_are_scoped_to_one_record(self):
        self.assertNotEqual(PHASE21, FORMAT)
        for version in (PHASE21, FORMAT, PHASE21):
            r = Record(variant="B", seed=2101, human=None, version=version, samples=1)
            self.assertEqual(r._run(advanced.get), version == FORMAT)
            self.assertTrue(advanced.get())
            r.act({"type": "step"})
            self.assertEqual(Record.restore(json.loads(json.dumps(r.export()))).export(), r.export())


class ContinuityTests(unittest.TestCase):
    def test_two_outside_votes_cancel_the_next_staged_quarrel(self):
        from momokuri.autoplay import _agreement

        for pressure, expected in ((1, Tactic.DISTANCE), (2, None)):
            g = Game("C", roles=C)
            g.resolve_night(divinations={4: 9})
            for i in sorted(g.alive):
                g.vote(i, 1 if 3 <= i < 3 + pressure else 3 if i == 9 else 9)
            play, message = _agreement(g.view(2), {1, 2}, 0)
            self.assertEqual(play, expected)
            self.assertTrue(message)

    def test_counterclaim_cannot_guard_a_dead_or_executed_target(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        g.claim(1, Claim(R.HUNTER))
        g.claim(4, Claim(R.SEER, 1, 1, True))
        execute(g, 3)
        g.resolve_night(attack=4, divinations={4: 2}, guards={6: 1})
        c = propose_claim(g.view(1))
        self.assertEqual((c.role, c.night), (R.HUNTER, 2))
        self.assertIn(c.target, g.alive - {1})
        g.claim(1, c)
        self.assertIsNone(propose_claim(g.view(1)))

    def test_original_phase21_export_and_paired_review(self):
        from examples.phase29 import pair

        # A finished browser-mode journal exported by commit 44996c1.
        old = Record(variant="B", seed=7201, human=None, version=PHASE21)
        for _ in range(36):
            old.act({"type": "step"})
        journal = old.export()
        self.assertEqual(journal["checksum"],
                         "a43f4eb78f3e6507de0c8ceddeec800e16c36b05a37a5d4bf323b774f0077fac")
        baseline = json.loads(json.dumps(dict(old.session.state(), record=journal)))
        current = Record(variant="B", seed=7201, human=None, version=PHASE29)
        while not current.session.game.outcome:
            current.act({"type": "step"})
        updated = json.loads(json.dumps(dict(current.session.state(), record=current.export())))
        a, b = pair(baseline, updated, "B", 7201)
        self.assertEqual((a["wolves"], b["games"]), (1, 1))
        self.assertTrue(0 <= b["brier"] <= 1)
        with self.assertRaises(ValueError):
            pair(updated, updated, "B", 7201)
        with self.assertRaises(ValueError):
            pair(baseline, dict(updated, roles=updated["roles"][::-1]), "B", 7201)
