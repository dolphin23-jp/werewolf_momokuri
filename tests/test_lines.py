"""All reads are conditional on the listener's own view at that instant."""

import unittest

from momokuri import Claim, Game, LineKind, Role, Tactic, decide, infer, propose_plan
from momokuri._wolf import staged_votes
from tests.test_game import B, F, execute, swap
from tests.test_wolf_lines import opening


def next_day(game, minority=(1, 2, 8)):
    for seat in sorted(game.alive):
        game.vote(seat, 4 if seat in minority else 8)
    game.resolve_night(attack=9, divinations={4: 3})


def cover(game, critic):
    game.nominate(critic, 2, "席2を吊ろう。")
    game.nominate(1, critic, f"席{critic}が怪しい。")


class LineTests(unittest.TestCase):
    def check_read(self, view, kind):
        base, after = infer(view, use_lines=False), infer(view)
        self.assertEqual(base._possible, after._possible)
        self.assertEqual(base.deductions, after.deductions)
        read, = after.lines
        self.assertEqual((read.kind, read.pair), (kind, (1, 2)))
        p, q = base.wolf_pairs()[read.pair], after.wolf_pairs()[read.pair]
        self.assertTrue(0 < q < 1)
        self.assertTrue(q > p if read.points > 0 else q < p)
        self.assertAlmostEqual(sum(after.wolf_pairs().values()), 1)
        self.assertAlmostEqual(sum(after.wolf_partners(1).values()), 1)
        self.assertAlmostEqual(after.wolf_partners(1)[2] * after.probability({1: Role.WOLF}), q)
        self.assertEqual(after.wolf_partners(view.seat), {})
        self.assertEqual(after.wolf_partners(0), {})
        return read

    def test_repeated_cover_credits_only_the_increment_and_can_be_quoted(self):
        game = opening(None)
        cover(game, 4)
        next_day(game, (1, 8))
        cover(game, 7)
        view = game.view(5)
        read = self.check_read(view, LineKind.COVER)
        self.assertLess(read.points, 1.5)
        self.assertEqual(read.citation, (3, 2))
        for seat in (1, 2, 4, 7):
            self.assertFalse(infer(game.view(seat)).lines)
        plan = propose_plan(view)
        self.assertEqual((plan.line, plan.cites, plan.target), (read, read.citation, 1))
        self.assertIn("席4", plan.text)
        self.assertIn("席7", plan.text)
        game.nominate(5, plan.target, plan.text, cites=plan.cites)
        self.assertEqual(game.view().events[-1].cites, read.citation)
        self.assertEqual(infer(game.view(5)).lines, (read,))

    def test_shared_minority_ballot_needs_an_independent_day(self):
        for minority in ((1, 2, 8), (8,)):
            game = opening(None)
            next_day(game, minority)
            self.assertFalse(infer(game.view(5)).lines)
            cover(game, 7)
            if 1 in minority:
                self.check_read(game.view(5), LineKind.ALIGN)
            else:
                self.assertFalse(infer(game.view(5)).lines)

    def test_execution_retains_possible_partner_without_revealing_role(self):
        game = opening(None)
        cover(game, 4)
        for seat in sorted(game.alive):
            game.vote(seat, 4 if seat in (1, 2) else 2)
        game.resolve_night(attack=9, divinations={4: 3})
        self.assertNotIn(2, game.alive)
        read = self.check_read(game.view(5), LineKind.PARTNER)
        self.assertIn("席2が狼なら", read.reason)
        self.assertAlmostEqual(infer(game.view(5)).probability({2: Role.WOLF}), 1)
        self.assertLess(infer(game.view(7)).probability({2: Role.WOLF}), 1)

    def test_actual_pact_and_hidden_roles_cannot_change_the_listeners_read(self):
        views = []
        for play, roles in ((Tactic.FEUD, swap(B, 0, 3)), (None, swap(swap(B, 0, 3), 2, 6))):
            game = Game("B", roles=roles)
            game.whisper(1, "相談", play=play)
            game.resolve_night(divinations={4: 3})
            game.nominate(1, 2, "席2を吊ろう。")
            game.nominate(2, 1, "席1が怪しい。")
            game.vote(1, 4)
            game.vote(2, 4)
            self.assertFalse(infer(game.view(5)).lines)
            for seat in sorted(game.alive - {1, 2}):
                game.vote(seat, 8 if seat != 8 else 4)
            game.resolve_night(attack=9, divinations={4: 3})
            views.append(game.view(5))
        self.assertEqual(*views)
        self.check_read(views[0], LineKind.FEUD)
        for flags in ({"use_votes": False}, {"use_claims": False}, {"use_lines": False}):
            self.assertEqual(infer(views[0], **flags).lines, ())

    def test_black_report_between_proposals_is_not_a_feud(self):
        game = opening(None)
        game.nominate(1, 4, "席4を吊ろう。")
        game.claim(4, Claim(Role.SEER, 1, 1, True))
        game.nominate(4, 1, "席1が狼だよ。")
        execute(game, 6)
        self.assertFalse(infer(game.view(7)).lines)

    def test_one_way_challenge_and_minority_vote(self):
        game = opening(None)
        game.nominate(1, 2, "席2を吊ろう。")
        next_day(game)
        self.check_read(game.view(5), LineKind.DISTANCE)

    def test_runoff_is_not_an_independent_day_of_opposition(self):
        game = opening(None)
        game.nominate(1, 2, "席2に入れるよ。")
        for _ in range(2):
            for voter in sorted(game.alive):
                game.vote(voter, voter % 9 + 1)
        self.assertFalse(infer(game.view(5)).lines)
        execute(game, 8)
        game.resolve_night(attack=9, divinations={4: 3})
        for seat in sorted(game.alive):
            game.vote(seat, 2 if seat == 1 else 4 if seat == 7 else 7)
        self.check_read(game.view(5), LineKind.RIVAL)


class AgreementTests(unittest.TestCase):
    def test_only_two_wolves_can_make_one_agreement_per_night(self):
        game = Game("F", roles=F)
        for actor, play in ((9, Tactic.FEUD), (1, Tactic.BUS), (2, "distance")):
            with self.assertRaises(ValueError):
                game.whisper(actor, "相談", play=play)
        game.whisper(1, "相談", play=Tactic.DISTANCE)
        with self.assertRaises(ValueError):
            game.whisper(2, "相談", play=Tactic.FEUD)
        self.assertFalse(game.view(9).private)
        self.assertEqual(game.view(1).private, game.view(2).private)
        game.resolve_night(divinations={4: 3})
        execute(game, 2)
        with self.assertRaises(ValueError):
            game.whisper(1, "相談", play=Tactic.FEUD)

    def test_feud_does_not_commit_to_a_partner_vote(self):
        game = opening()
        for seat in (1, 2):
            plan = propose_plan(game.view(seat))
            game.nominate(seat, plan.target, plan.text)
        game.open_voting()
        for seat in (1, 2):
            self.assertEqual(staged_votes(game.view(seat), 0), {1, 2})
            choice = decide(game.view(seat), samples=1)
            self.assertNotEqual(choice.target, 3 - seat)
            self.assertIn(3 - seat, {o.target for o in choice.ranking})

    def test_distance_can_be_real_but_pressure_or_fox_cancels_it(self):
        game = opening(Tactic.DISTANCE)
        game.nominate(1, 2, "席2を吊ろう。")
        self.assertEqual(staged_votes(game.view(1), 0), {2})
        self.assertEqual(staged_votes(game.view(2), 0.5), {1, 2})
        game.nominate(7, 2, "私も席2に入れる。")
        self.assertEqual(staged_votes(game.view(1), 0), {1, 2})

    def test_late_black_report_overrides_the_agreement(self):
        game = opening()
        game.nominate(1, 2, "席2が気になる。")
        game.claim(1, Claim(Role.SEER, 1, 2, True))
        for seat in (1, 2):
            self.assertEqual(staged_votes(game.view(seat), 0), {2})

    def test_single_outsider_can_prevent_a_staged_exchange(self):
        for play in (Tactic.FEUD, Tactic.DISTANCE):
            game = opening(play)
            game.nominate(7, 1, "席1を疑っているよ。")
            answer = propose_plan(game.view(1))
            self.assertTrue(answer is None or answer.tactic is not play)
            self.assertEqual(propose_plan(game.view(2)).tactic, Tactic.DEFEND)
