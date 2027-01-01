"""A speaker's private objective must stay separate from the published statement."""

import unittest

from examples.debate import position
from momokuri import (
    Claim, Game, Phase, Plan, Role, Speech, Tactic, VoteReason,
    propose_nomination, propose_plan, propose_statement,
)
from tests.test_game import B, C, F, execute, swap


def opening(seer=4):
    # Wolves 1 and 2. A villager dies at seat 0, so both wolves are far from parity.
    roles = swap(B, 0, 3)
    if seer != 4:
        roles = swap(roles, 4, seer)
    game = Game("B", roles=roles)
    game.resolve_night(divinations={seer: 2})
    return game


class DiscussionPlanTests(unittest.TestCase):
    def test_one_accuser_repeating_a_black_still_counts_as_one_voice(self):
        g = opening()
        for _ in range(2):
            g.claim(4, Claim(Role.SEER, 1, 2, True))
            g.nominate(4, 2, "席2に入れる。")
        g.speak(7, "席4は席2に黒を出したんだね。")
        before = g.view(1)
        plan = propose_plan(before)
        self.assertIsInstance(plan, Plan)
        self.assertEqual((plan.tactic, plan.focus, plan.target), (Tactic.DEFEND, 2, 4))
        self.assertIsNone(plan.reason)
        self.assertIsNone(plan.previous)
        self.assertIsNone(plan.trust)
        self.assertEqual(propose_nomination(before), (plan.target, plan.text))
        self.assertEqual(before, g.view(1))

    def test_only_a_second_public_voice_makes_the_partner_a_sacrifice(self):
        g = opening()
        g.claim(4, Claim(Role.SEER, 1, 2, True))
        defense = propose_plan(g.view(1))
        self.assertIs(defense.tactic, Tactic.DEFEND)
        for voter in (3, 5, 6):
            g.vote(voter, 2)
        self.assertEqual(propose_plan(g.view(1)), defense)
        g.nominate(7, 2, "席2の処刑に賛成。")
        sacrifice = propose_plan(g.view(1))
        self.assertEqual((sacrifice.tactic, sacrifice.focus, sacrifice.target), (Tactic.BUS, 2, 2))
        g.nominate(7, 6, "やっぱり席6。")
        self.assertIs(propose_plan(g.view(1)).tactic, Tactic.DEFEND)

    def test_wolfs_own_report_controls_whether_they_can_accuse_a_partner(self):
        for black in (False, True):
            with self.subTest(black=black):
                g = opening()
                g.claim(1, Claim(Role.SEER, 1, 2, black))
                if not black:
                    g.claim(4, Claim(Role.SEER, 1, 2, True))
                    g.nominate(7, 2, "席2を吊ろう。")
                plan = propose_plan(g.view(1))
                if black:
                    self.assertEqual((plan.tactic, plan.target), (Tactic.BUS, 2))
                else:
                    self.assertEqual((plan.tactic, plan.target), (Tactic.DEFEND, 4))

    def test_accused_wolf_responds_to_the_outsider_not_their_partner(self):
        g = opening()
        for actor in (1, 4):
            g.claim(actor, Claim(Role.SEER, 1, 2, True))
        plan = propose_plan(g.view(2))
        self.assertEqual(plan.target, 4)
        self.assertIsNot(plan.tactic, Tactic.BUS)

    def test_probable_living_fox_discourages_sacrifice_even_on_a_large_board(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 2})
        g.claim(4, Claim(Role.SEER, 1, 2, True))
        g.nominate(7, 2, "席2を吊ろう。")
        plan = propose_plan(g.view(1))
        self.assertEqual((plan.tactic, plan.target), (Tactic.DEFEND, 4))

    def test_no_sacrifice_close_to_parity(self):
        g = opening()
        execute(g, 6)
        g.resolve_night(attack=8, divinations={4: 3})
        execute(g, 5)
        g.resolve_night(attack=7, divinations={4: 2})
        self.assertEqual(g.alive, {1, 2, 3, 4, 9})
        g.claim(4, Claim(Role.SEER, 3, 2, True))
        g.nominate(3, 2, "席2を吊ろう。")
        plan = propose_plan(g.view(1))
        self.assertEqual((plan.tactic, plan.target), (Tactic.DEFEND, 4))

    def test_shared_speech_has_neither_true_role_nor_private_strategy(self):
        genuine, bluff = opening(), opening(seer=6)
        self.assertNotEqual(genuine.view(4).private, bluff.view(4).private)
        plans = []
        for game in (genuine, bluff):
            game.claim(4, Claim(Role.SEER, 1, 2, True))
            plan = propose_plan(game.view(1))
            plans.append(plan)
            game.nominate(1, plan.target, plan.text)
            public = game.view()
            self.assertFalse(public.known_roles or public.private)
            message = public.events[-1]
            self.assertIsInstance(message, Speech)
            self.assertEqual((message.nomination, message.text), (4, plan.text))
            self.assertEqual(message, game.view(8).events[-1])
            self.assertIsNone(game.view(1).own_vote)
            for field in ("tactic", "focus", "role", "plan"):
                self.assertFalse(hasattr(message, field))
                self.assertFalse(hasattr(public, field))
        self.assertEqual(*plans)
        self.assertEqual(genuine.view(8), bluff.view(8))

    def test_spy_cannot_act_as_a_wolf_sacrificing_a_teammate(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 2})
        g.claim(4, Claim(Role.SEER, 1, 2, True))
        g.nominate(5, 2, "席2を吊ろう。")
        g.claim(9, Claim(Role.SEER, 1, 2, True))
        g.claim(6, Claim(Role.SEER, 1, 9, True))
        plan = propose_plan(g.view(9))
        self.assertEqual(plan.target, 6)
        self.assertNotIn(plan.tactic, (Tactic.DEFEND, Tactic.BUS))

    def test_published_support_is_visible_and_can_change_the_wolfs_plan(self):
        g = opening()
        g.claim(4, Claim(Role.SEER, 1, 2, True))
        plan = propose_plan(g.view(8))
        self.assertEqual((plan.target, plan.trust), (2, 4))
        self.assertIsNone(plan.tactic)
        self.assertIs(propose_plan(g.view(1)).tactic, Tactic.DEFEND)
        g.nominate(8, plan.target, plan.text, trust=plan.trust)
        self.assertEqual(g.view().events[-1].trust, 4)
        self.assertIsNone(propose_plan(g.view(8)))
        self.assertIs(propose_plan(g.view(1)).tactic, Tactic.BUS)

    def test_challenge_preserves_the_exact_public_ballot_citation(self):
        g = position()
        view = g.view(3)
        plan = propose_plan(view)
        self.assertIsInstance(plan.reason, VoteReason)
        self.assertEqual(plan.reason, propose_statement(view))
        self.assertEqual(plan.target, plan.reason.actor)
        self.assertIsNone(plan.tactic)
        g.challenge(3, plan.reason)
        self.assertEqual(g.view().events[-1].reason, plan.reason)

    def test_only_a_living_seat_can_plan_while_discussion_is_open(self):
        g = opening()
        with self.assertRaises(ValueError):
            propose_plan(g.view())
        self.assertIsNone(propose_plan(g.view(0)))
        g.claim(4, Claim(Role.SEER, 1, 2, True))
        g.open_voting()
        self.assertIsNone(propose_plan(g.view(1)))
        execute(g, 2)
        self.assertIsNone(propose_plan(g.view(1)))
        g.resolve_night(attack=6, divinations={4: 1})
        self.assertIsNone(propose_plan(g.view(2)))
        plan = propose_plan(g.view(1))
        if plan:
            self.assertNotIn(plan.tactic, (Tactic.DEFEND, Tactic.BUS))
            self.assertIn(plan.target, g.alive - {1})
        execute(g, 1)
        self.assertIs(g.phase, Phase.ENDED)
        self.assertIsNone(propose_plan(g.view(4)))
