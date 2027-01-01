"""Information that should survive a small and potentially unlucky simulation."""

import unittest

from momokuri import Claim, Evidence, Game, Move, Preference, Role, Rules, decide, infer, propose_plan
from momokuri.strategy import _focus, _needs_more
from tests.test_game import A, B, C, F, execute, swap


def both_wolves_read():
    game = Game("B", roles=swap(B, 0, 3), seed=0)
    game.resolve_night(divinations={4: 1})
    execute(game, 7)
    game.resolve_night(attack=8, divinations={4: 2})
    return game


def focus(game, seat, move):
    view = game.view(seat)
    return _focus(view, dict(view.known_roles)[seat], move, infer(view))


class InformationTests(unittest.TestCase):
    def test_seer_can_use_two_private_blacks_but_a_bystander_cannot(self):
        game = both_wolves_read()
        choice = decide(game.view(4), seed=0, samples=1)
        self.assertIn(choice.target, {1, 2})
        self.assertEqual({o.target for o in choice.ranking}, game.alive - {4})
        game.claim(4, Claim(Role.SEER, 1, 1, True))
        game.claim(4, Claim(Role.SEER, 2, 2, True))
        bystander = game.view(5)
        strong = Evidence("assumption", {1: Role.WOLF, 2: Role.WOLF}, 60)
        belief = infer(bystander, evidence=[strong])
        self.assertGreater(belief.probability(strong.assignment), 0.999)
        self.assertFalse(_focus(bystander, Role.MEDIUM, Move.VOTE, belief))
        for seat, target in zip(sorted(game.alive), (2, 1, 1, 2, 3, 3, 4)):
            game.vote(seat, target)
        self.assertEqual(game.round, 2)
        self.assertFalse(focus(game, 4, Move.VOTE))

    def test_known_blacks_are_not_read_twice_and_wolves_can_force_parity(self):
        game = both_wolves_read()
        execute(game, 9)
        self.assertNotIn(decide(game.view(4), seed=1, samples=1).target, {1, 2})
        game.resolve_night(attack=6, divinations={4: 3})
        game.claim(1, Claim(Role.SEER, 1, 2, True))
        game.nominate(1, 2, "席2を疑ってる。")
        vote = decide(game.view(1), samples=1)
        self.assertNotEqual(vote.target, 2)
        execute(game, vote.target)
        self.assertIn(1, game.outcome.winners)

    def test_first_night_fox_is_an_execution_target_not_a_guard_target(self):
        game = Game("A", roles=A, seed=0)
        game.resolve_night(divinations={4: 1, 5: 2})
        execute(game, 7)
        self.assertNotIn(0, focus(game, 6, Move.GUARD))
        self.assertIn(0, focus(game, 4, Move.DIVINE))
        game.resolve_night(attack=8, divinations={4: 2, 5: 3}, guards={6: 4})
        self.assertEqual(focus(game, 4, Move.VOTE), {0, 1, 2})
        self.assertIn(decide(game.view(4), seed=13, samples=1).target, {0, 1, 2})
        execute(game, 1)
        game.resolve_night(attack=3, divinations={4: 9, 5: 6}, guards={6: 4})
        self.assertEqual(decide(game.view(4), samples=1).target, 0)

    def test_a_fox_revived_in_c_can_be_cursed_again(self):
        game = Game("C", roles=C, rules=Rules(revival_rate=1), seed=0)
        game.resolve_night(divinations={4: 8})
        execute(game, 9)
        game.resolve_night(attack=5, divinations={4: 1}, guards={6: 4})
        execute(game, 3)
        game.resolve_night(attack=4, divinations={4: 2}, guards={6: 4}, revive=8)
        execute(game, 1)
        choices = focus(game, 4, Move.DIVINE)
        self.assertIn(8, choices)
        self.assertNotIn(2, choices)

    def test_one_lucky_win_deserves_a_second_sample(self):
        win, loss = Preference.WIN, Preference.LOSS
        self.assertTrue(_needs_more([win], [loss]))
        self.assertTrue(_needs_more([win, loss, loss], [loss] * 3))
        self.assertFalse(_needs_more([loss], [loss]))
        self.assertFalse(_needs_more([win] * 3, [loss] * 3))


class PersonalObjectives(unittest.TestCase):
    def test_slave_starts_a_vote_without_naming_the_noble_role(self):
        game = Game("B", roles=swap(B, 0, 3), seed=0)
        game.resolve_night(divinations={4: 1})
        self.assertFalse(focus(game, 9, Move.VOTE))  # No discussion.
        plan = propose_plan(game.view(9))
        self.assertEqual(plan.target, 3)
        self.assertNotIn("貴族", plan.text)
        self.assertNotIn("奴隷", plan.text)
        game.nominate(9, plan.target, plan.text)
        self.assertEqual(decide(game.view(9), samples=1).target, 3)
        execute(game, 3)
        game.resolve_night(attack=7, divinations={4: 2})
        self.assertFalse(focus(game, 9, Move.VOTE))

    def test_slave_will_not_force_parity_just_to_execute_the_noble(self):
        game = both_wolves_read()
        execute(game, 5)
        game.resolve_night(attack=6, divinations={4: 3})
        game.nominate(1, 3, "席3を吊ろう。")
        view = game.view(9)
        two = infer(view, evidence=[Evidence("two", {1: Role.WOLF, 2: Role.WOLF}, 30)])
        self.assertFalse(_focus(view, Role.SLAVE, Move.VOTE, two))

    def test_spy_can_switch_to_public_countercandidate_without_seeing_live_votes(self):
        game = Game("F", roles=F, seed=0)
        game.resolve_night(divinations={4: 1})
        game.nominate(4, 1, "席1が怪しい。")
        game.nominate(1, 4, "私は席4。")
        game.nominate(9, 3, "席3が気になる。")
        self.assertTrue(focus(game, 9, Move.VOTE).isdisjoint({1, 2}))
        game.vote(2, 4)
        self.assertNotEqual(focus(game, 9, Move.VOTE), {4})
        game.nominate(2, 4, "私も席4。")
        self.assertEqual(decide(game.view(9), samples=1).target, 4)

    def test_spy_keeps_endgame_options_when_departure_is_at_stake(self):
        game = Game("F", roles=F, seed=0)
        game.resolve_night(divinations={4: 1})
        execute(game, 7)
        game.resolve_night(attack=3, divinations={4: 2}, guards={6: 4})
        execute(game, 5)
        game.resolve_night(attack=4, divinations={4: 2}, guards={6: 4})
        self.assertEqual(len(game.alive), 6)
        game.nominate(4, 1, "席1に投票するよ。")
        for seat in (1, 2):
            game.nominate(seat, 4, "席4が気になる。")
        self.assertFalse(focus(game, 9, Move.VOTE))
