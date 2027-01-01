"""Public assertions, private plans and their effect on seat-local beliefs."""

import unittest

from momokuri import Claim, Game, Howl, Role as R, Whisper, active_claims, infer, records
from momokuri.claims import black_reports
from tests.test_game import A, C, F, execute, swap


class PublicActionsTests(unittest.TestCase):
    def test_truth_and_bluff_have_identical_public_structure(self):
        real = Game("C", roles=C)
        bluff = Game("C", roles=swap(C, 4, 9))
        real.resolve_night(divinations={4: 1})
        bluff.resolve_night(divinations={9: 2})
        report = Claim(R.SEER, 1, 1, True)
        for g in (real, bluff):
            g.claim(4, report)
            event = g.view().events[-1]
            self.assertEqual(event.claim, report)
            self.assertIn("●", event.text)
            self.assertEqual(g.minutes, 720 - event.minutes)
        self.assertNotEqual(real.view(4).private, bluff.view(4).private)
        self.assertEqual(real.view(), bluff.view())
        self.assertEqual(real.view(3), bluff.view(3))
        self.assertEqual(infer(real.view(3)), infer(bluff.view(3)))

    def test_nomination_is_public_and_can_differ_from_the_private_vote(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        g.nominate(3, 2, "席2に投票する")
        public, other = g.view(), g.view(2)
        self.assertEqual(public.events[-1].nomination, 2)
        self.assertIsNone(public.events[-1].claim)
        self.assertIsNone(g.view(3).own_vote)
        g.vote(3, 1)
        self.assertEqual(g.view(3).own_vote, 1)
        self.assertEqual((g.view(), g.view(2)), (public, other))

    def test_wolf_assignment_stays_out_of_spy_and_public_views(self):
        g = Game("F", roles=F)
        with self.assertRaises(ValueError):
            g.whisper(1, "潜伏", fake_seer=9)
        g.whisper(1, "占いを頼む", fake_seer=2)
        self.assertEqual(g.view().events, (Howl(1),))
        self.assertEqual(g.view(9).private, ())
        for wolf in (1, 2):
            self.assertEqual(g.view(wolf).private, (Whisper(1, 1, "占いを頼む", 2),))
        g.resolve_night(divinations={4: 1})
        execute(g, 3)
        with self.assertRaises(ValueError):
            g.whisper(1, "再指定", fake_seer=2)

    def test_bad_shapes_and_rejected_actions_leave_the_ledger_unchanged(self):
        for args in (
            ("seer",), (R.SEER, 1, 4), (R.SEER, 1, False, True),
            (R.MEDIUM, 1, 3, False), (R.HUNTER, 2, 3, True),
            (R.MAGICIAN, 2, 3), (R.VILLAGER, 1, 2), (R.SEER, 1, 3, False, True),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Claim(*args)
        g = Game("C", roles=C)
        with self.assertRaises(ValueError):
            g.claim(4, Claim(R.SEER))
        g.resolve_night(divinations={4: 1})
        before = g.view()
        for action, args in (
            (g.claim, (0, Claim(R.SEER))), (g.claim, (4, Claim(R.SEER, retract=True))),
            (g.claim, (4, Claim(R.SEER, 2, 3, False))), (g.claim, (4, Claim(R.SEER, 1, 4, True))),
            (g.nominate, (4, 0, "死者")), (g.nominate, (4, 4, "自分")),
        ):
            with self.assertRaises(ValueError):
                action(*args)
            self.assertEqual(g.view(), before)


class TestimonyTests(unittest.TestCase):
    def test_one_source_one_weight_retraction_restores_prior(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        listener, speaker = infer(g.view(3)), infer(g.view(7))
        report = Claim(R.SEER, 1, 1, True)
        g.claim(7, report)
        heard = infer(g.view(3))
        for hypothesis in ({7: R.SEER}, {1: R.WOLF}):
            self.assertGreater(heard.probability(hypothesis), listener.probability(hypothesis))
        self.assertEqual(heard.count, listener.count)
        self.assertTrue(heard.allows({7: R.MAGICIAN, 1: R.VILLAGER}))
        self.assertEqual(infer(g.view(3), use_claims=False), listener)
        self.assertEqual(infer(g.view(7)), speaker)
        g.claim(7, report)
        g.speak(8, "席7が席1に黒を出した")
        self.assertEqual(records(g.view().events), {7: (report,)})
        self.assertEqual(infer(g.view(3)), heard)
        g.claim(7, Claim(R.SEER, retract=True))
        self.assertEqual(infer(g.view(3)), listener)
        self.assertFalse(records(g.view().events))
        self.assertEqual(g.view().events[1].claim, report)

    def test_conflicting_reports_lose_support_and_switch_resets_history(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        black, white = Claim(R.SEER, 1, 1, True), Claim(R.SEER, 1, 1, False)
        g.claim(7, black)
        before = infer(g.view())
        g.claim(7, white)
        after = infer(g.view())
        self.assertEqual(records(g.view().events)[7], (black, white))
        self.assertLess(after.probability({7: R.SEER}), before.probability({7: R.SEER}))
        self.assertEqual(after.count, before.count)
        self.assertEqual(black_reports(g.view().events), {1: {7}})
        g.claim(7, Claim(R.MEDIUM))
        execute(g, 7)
        self.assertEqual(active_claims(g.view().events), {7: R.MEDIUM})
        self.assertFalse(black_reports(g.view().events))

    def test_private_black_reading_overrides_another_seers_white(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 3})
        seer, villager = infer(g.view(4)), infer(g.view(3))
        g.claim(5, Claim(R.SEER, 1, 1, False))
        informed, other = infer(g.view(4)), infer(g.view(3))
        self.assertEqual(informed.possible_roles(1), {R.WOLF})
        self.assertLess(informed.probability({5: R.SEER}), seer.probability({5: R.SEER}))
        self.assertGreater(other.probability({5: R.SEER}), villager.probability({5: R.SEER}))
        self.assertLess(other.probability({1: R.WOLF}), villager.probability({1: R.WOLF}))

    def test_only_the_second_seer_could_have_caused_the_curse(self):
        g = Game("A", roles=swap(A, 0, 8))
        g.resolve_night(divinations={4: 3, 5: 8})
        prior, public = infer(g.view(4)), infer(g.view())
        # The public can imagine seat 4 divining the fox, but seat 4 cannot.
        g.claim(5, Claim(R.SEER, 1, 3, False))
        informed = infer(g.view(4))
        seer = {5: R.SEER}
        self.assertEqual(informed.count, prior.count)
        self.assertTrue(informed.allows(seer))
        self.assertLessEqual(informed.probability(seer), prior.probability(seer))
        self.assertGreater(infer(g.view()).probability(seer), public.probability(seer))

    def test_wolf_checks_guard_report_against_private_attack(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 8})
        execute(g, 9)
        g.resolve_night(attack=3, divinations={4: 1}, guards={6: 3})
        prior, public = infer(g.view(1)), infer(g.view())
        # The fox is dead. Only a guard on the actual attack target can explain this dawn.
        g.claim(7, Claim(R.HUNTER, 2, 5))
        informed = infer(g.view(1))
        hunter = {7: R.HUNTER}
        self.assertEqual(informed.count, prior.count)
        self.assertTrue(informed.allows(hunter))
        self.assertLessEqual(informed.probability(hunter), prior.probability(hunter))
        self.assertGreater(infer(g.view()).probability(hunter), public.probability(hunter))

    def test_two_individually_plausible_guard_reports_can_conflict(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 8})
        execute(g, 9)
        g.resolve_night(attack=3, divinations={4: 2}, guards={6: 1, 7: 3})
        pair = {6: R.HUNTER, 7: R.HUNTER}
        g.claim(6, Claim(R.HUNTER, 2, 1))
        one = infer(g.view(1))
        g.claim(7, Claim(R.HUNTER, 2, 2))
        conflict = infer(g.view(1))
        self.assertTrue(conflict.allows(pair))
        self.assertLess(conflict.probability(pair), one.probability(pair))
        g.claim(7, Claim(R.HUNTER, retract=True))
        g.claim(7, Claim(R.HUNTER, 2, 3))
        self.assertGreater(infer(g.view(1)).probability(pair), one.probability(pair))

    def test_medium_must_report_on_the_executed_seat(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=3, divinations={4: 2}, guards={6: 4})
        g.claim(5, Claim(R.MEDIUM, 2, 3, False))
        attack_victim = infer(g.view())
        g.claim(5, Claim(R.MEDIUM, retract=True))
        g.claim(5, Claim(R.MEDIUM, 2, 1, True))
        executed = infer(g.view())
        self.assertEqual(executed.count, attack_victim.count)
        medium = {5: R.MEDIUM}
        self.assertGreater(executed.probability(medium), attack_victim.probability(medium))
