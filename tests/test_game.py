"""Scenario tests that reach each board through legal orders and ballots."""

import unittest
from dataclasses import FrozenInstanceError

from momokuri import (
    Ability, Action, Cause, Dawn, Game, Howl, Phase, Role, Rules, Side, Whisper,
)

# In each village, 1 and 2 are wolves and 4 is a seer.
BASE = (Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER)
A = (Role.FOX, *BASE, Role.SEER, Role.HUNTER, Role.MADMAN, Role.VILLAGER, Role.BAT)
B = (Role.NOBLE, *BASE, Role.MEDIUM, Role.MADMAN, Role.VILLAGER, Role.VILLAGER, Role.SLAVE)
C = (Role.VILLAGER, *BASE, Role.MEDIUM, Role.HUNTER, Role.MAGICIAN, Role.FOX, Role.MADMAN)
F = (Role.VILLAGER, *BASE, Role.MEDIUM, Role.HUNTER, Role.HUNTER, Role.FOX, Role.SPY)


def swap(roles, a, b):
    result = list(roles)
    result[a], result[b] = result[b], result[a]
    return tuple(result)


def execute(game, target):
    other = min(game.alive - {target})
    for voter in sorted(game.alive):
        game.vote(voter, target if voter != target else other)


class ViewTests(unittest.TestCase):
    def test_only_the_spy_knows_wolves_not_reverse(self):
        g = Game("F", roles=F)
        self.assertEqual(g.view().known_roles, ())
        self.assertEqual(dict(g.view(1).known_roles), {1: Role.WOLF, 2: Role.WOLF})
        self.assertEqual(dict(g.view(9).known_roles), {1: Role.WOLF, 2: Role.WOLF, 9: Role.SPY})
        self.assertEqual(dict(g.view(6).known_roles), {6: Role.HUNTER})
        g.whisper(1, "明日は潜伏")
        self.assertEqual(g.view(2).private, (Whisper(1, 1, "明日は潜伏"),))
        self.assertEqual(g.view(9).events, (Howl(1),))
        self.assertFalse(g.view(9).private)
        with self.assertRaises(ValueError):
            g.whisper(9, "狼の仲間")
        with self.assertRaises(ValueError):
            g.view(-1)

    def test_hidden_f_slot_and_orders_do_not_change_ordinary_view(self):
        views = []
        for slot, target in ((Role.SPY, 1), (Role.MADMAN, 3)):
            g = Game("F", roles=(*F[:-1], slot))
            before = g.view(3)
            g.resolve_night(divinations={4: target})
            self.assertEqual(before.phase, Phase.NIGHT)
            self.assertFalse(before.events)
            with self.assertRaises(FrozenInstanceError):
                before.day = 2
            views.append(g.view(3))
        self.assertEqual(*views)

    def test_first_victim_can_act_then_cannot_read_secret_roles(self):
        g = Game("C", roles=swap(C, 0, 4))
        g.resolve_night(divinations={0: 1})
        self.assertNotIn(0, g.alive)
        self.assertEqual(g.view(0).private, (Action(1, Ability.DIVINE, 1, True),))
        self.assertEqual(g.view(0).known_roles, ((0, Role.SEER),))
        self.assertFalse(g.view(4).private)
        with self.assertRaises(ValueError):
            g.speak(0, "霊界から")

    def test_same_missing_seats_hide_which_one_departed(self):
        views = []
        for roles, attack in ((F, 3), (swap(F, 3, 9), 9)):
            g = Game("F", roles=roles, seed=0)
            g.resolve_night(divinations={4: 1})
            execute(g, 8)
            g.resolve_night(attack=attack, guards={6: 7, 7: 6}, divinations={4: 2}, depart=True)
            views.append(g.view(4))
        self.assertEqual(*views)

    def test_seed_and_role_request(self):
        left = Game("F", requested=Role.SPY, seat=3, seed=29)
        right = Game("F", requested=Role.SPY, seat=3, seed=29)
        self.assertEqual(left.roles, right.roles)
        self.assertIs(left.roles[3], Role.SPY)
        self.assertEqual(left.view(2), right.view(2))
        with self.assertRaises(ValueError):
            Game("A", roles=A, requested=Role.WOLF)


class NightTests(unittest.TestCase):
    def test_rule_configuration(self):
        for kwargs in ({"first_revival_rate": 1.1}, {"spy_rate": -1}, {"revival_rate": True},
                       {"revival_rate": float("nan")}, {"allow_skip_revival": 0},
                       {"departure_before_attack": "False"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Rules(**kwargs)
        for rate, slot in ((0, Role.MADMAN), (1, Role.SPY)):
            self.assertIn(slot, Game("F", rules=Rules(spy_rate=rate)).roles)

    def test_fox_survives_fixed_attack_and_participates(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 1, 5: 3})
        self.assertEqual(g.alive, frozenset(range(10)))
        self.assertEqual(g.view().events, (Dawn(2, (), None),))
        self.assertEqual(g.view(4).private, (Action(1, Ability.DIVINE, 1, True),))
        self.assertEqual(g.view(5).private, (Action(1, Ability.DIVINE, 3, False),))
        g.speak(0, "おはよう")
        execute(g, 1)
        g.resolve_night(attack=0, guards={6: 4}, divinations={4: 2, 5: 4})
        self.assertIn(0, g.alive)
        execute(g, 2)
        self.assertIs(g.outcome.side, Side.FOX)
        self.assertEqual(g.outcome.winners, {0, 9})
        self.assertEqual(dict(g.view().known_roles), dict(enumerate(A)))

    def test_double_divination_on_attacked_fox_causes_one_death(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 0, 5: 0})
        self.assertEqual(g.reports[0].deaths, ((0, Cause.CURSE),))
        self.assertEqual(g.view().events, (Dawn(2, (0,), None),))
        self.assertFalse(g.view(4).private[0].is_wolf)

    def test_guard_does_not_prevent_curse_and_dead_seer_still_acts(self):
        g = Game("A", roles=swap(A, 0, 8))
        g.resolve_night(divinations={4: 5, 5: 6})
        execute(g, 7)
        g.resolve_night(attack=4, guards={6: 8}, divinations={4: 8, 5: 2})
        self.assertEqual(dict(g.reports[-1].deaths), {4: Cause.ATTACK, 8: Cause.CURSE})
        self.assertCountEqual(g.view().events[-1].missing, [4, 8])
        self.assertIsNone(g.view(6).private[-1].is_wolf)

    def test_initial_noble_substitution_and_later_attack_without_slave(self):
        g = Game("B", roles=B)
        self.assertEqual(dict(g.view(0).known_roles), {0: Role.NOBLE})
        self.assertEqual(dict(g.view(9).known_roles), {0: Role.NOBLE, 9: Role.SLAVE})
        g.resolve_night(divinations={4: 1})
        self.assertEqual(g.reports[0].deaths, ((9, Cause.SUBSTITUTE),))
        self.assertIn(0, g.alive)
        execute(g, 1)
        g.resolve_night(attack=0, divinations={4: 2})
        self.assertNotIn(0, g.alive)
        self.assertEqual(g.view(5).private, (Action(2, Ability.MEDIUM, 1, True),))
        execute(g, 2)
        self.assertIn(9, g.outcome.winners)

    def test_invalid_orders_do_not_partially_resolve(self):
        g = Game("A", roles=A, seed=7)
        valid = {4: 1, 5: 3}
        before = [g.view(i) for i in range(10)]
        for orders in (
            {}, {"divinations": {4: 1}}, {"divinations": {4: 4, 5: 1}},
            {"divinations": {4: 1, 5: True}}, {"divinations": {4: 1, 5: 3, 2: 1}},
            {"divinations": valid, "attack": 3}, {"divinations": valid, "attack": False},
            {"divinations": valid, "guards": {6: 8}}, {"divinations": valid, "revive": 3},
            {"divinations": valid, "depart": True},
        ):
            with self.subTest(orders=orders), self.assertRaises(ValueError):
                g.resolve_night(**orders)
            self.assertFalse(g.reports)
            self.assertEqual(before, [g.view(i) for i in range(10)])
        g.resolve_night(divinations=valid)
        with self.assertRaises(ValueError):
            g.resolve_night(divinations=valid)
        execute(g, 5)
        for attack, guards in ((1, {6: 4}), (5, {6: 4}), (3, {}), (3, {6: 6}), (3, {6: 5})):
            with self.assertRaises(ValueError):
                g.resolve_night(attack=attack, guards=guards, divinations={4: 2})
        g.resolve_night(attack=3, guards={6: 3}, divinations={4: 2})
        self.assertIn(3, g.alive)


class RevivalTests(unittest.TestCase):
    def night_three(self, **rules):
        g = Game("C", roles=C, rules=Rules(**rules))
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        with self.assertRaises(ValueError):
            g.resolve_night(attack=3, divinations={4: 2}, guards={6: 7}, revive=0)
        g.resolve_night(attack=3, divinations={4: 2}, guards={6: 7})
        execute(g, 8)
        return g

    def test_first_victim_returns_and_can_vote(self):
        g = self.night_three(first_revival_rate=1, revival_rate=0, allow_skip_revival=False)
        orders = dict(attack=5, divinations={4: 6}, guards={6: 2})
        for invalid in (None, 5, -1, False):
            with self.assertRaises(ValueError):
                g.resolve_night(**orders, revive=invalid)
        alive = g.alive
        g.resolve_night(**orders, revive=0)
        self.assertEqual(len(g.alive), len(alive))
        self.assertEqual(g.view().events[-1], Dawn(4, (5,), 0))
        g.vote(0, 2)

    def test_revival_failure_is_not_public(self):
        g = self.night_three(revival_rate=0)
        g.resolve_night(attack=6, guards={6: 5}, divinations={4: 5}, revive=1)
        self.assertNotIn(1, g.alive)
        self.assertEqual(g.view(7).private[-1], Action(3, Ability.REVIVE, 1))
        self.assertEqual(g.view().events[-1], Dawn(4, (6,), None))

    def test_only_revived_wolf_causes_parity_on_this_board(self):
        for target, expected in ((1, Side.WOLVES), (3, None), (8, None)):
            with self.subTest(target=target):
                g = self.night_three(revival_rate=1)
                g.resolve_night(attack=5, divinations={4: 6}, guards={6: 2})
                execute(g, 6)
                self.assertEqual(g.alive, {2, 4, 7, 9})
                g.resolve_night(attack=9, divinations={4: 7}, revive=target)
                self.assertIn(target, g.alive)
                self.assertEqual(g.outcome.side if g.outcome else None, expected)

    def test_revival_resolves_before_victory_check(self):
        g = Game("C", roles=C, rules=Rules(first_revival_rate=1))
        g.resolve_night(divinations={4: 8})
        execute(g, 3)
        g.resolve_night(attack=5, divinations={4: 6}, guards={6: 7})
        execute(g, 9)
        self.assertEqual(g.alive, {1, 2, 4, 6, 7})
        g.resolve_night(attack=4, divinations={4: 1}, guards={6: 7}, revive=0)
        self.assertEqual(g.alive, {0, 1, 2, 6, 7})
        self.assertIs(g.phase, Phase.DAY)


class SpyTests(unittest.TestCase):
    def test_two_guards_and_spy_departure_collision(self):
        for early, protected in ((True, False), (False, True), (False, False)):
            with self.subTest(early=early, protected=protected):
                g = Game("F", roles=F, rules=Rules(departure_before_attack=early))
                with self.assertRaises(ValueError):
                    g.resolve_night(divinations={4: 1}, depart=True)
                g.resolve_night(divinations={4: 1})
                execute(g, 3)
                guards = {6: 9 if protected else 7, 7: 6}
                g.resolve_night(attack=9, guards=guards, divinations={4: 5}, depart=True)
                self.assertEqual(g.departed, {9} if early or protected else set())
                self.assertEqual(g.view().events[-1], Dawn(3, (9,), None))
                self.assertNotIn(9, g.alive)
                self.assertEqual(g.view(7).private, (Action(2, Ability.GUARD, 6),))

    def test_departing_in_time_is_necessary_for_personal_win(self):
        for leave in (True, False):
            g = Game("F", roles=F)
            g.resolve_night(divinations={4: 8})
            execute(g, 3)
            g.resolve_night(attack=5, divinations={4: 2}, guards={6: 7, 7: 6})
            execute(g, 4)
            self.assertEqual(g.alive, {1, 2, 6, 7, 9})
            g.resolve_night(attack=6, guards={6: 7, 7: 1}, depart=leave)
            self.assertIs(g.outcome.side, Side.WOLVES)
            self.assertEqual(9 in g.outcome.winners, leave)

    def test_departing_too_early_can_hand_the_game_to_the_fox(self):
        for leave in (True, False):
            g = Game("F", roles=swap(F, 0, 8))
            g.resolve_night(divinations={4: 1})
            execute(g, 3)
            g.resolve_night(attack=5, divinations={4: 2}, guards={6: 7, 7: 6})
            execute(g, 4)
            self.assertEqual(g.alive, {0, 1, 2, 6, 7, 8, 9})
            g.resolve_night(attack=8, guards={6: 7, 7: 6}, depart=leave)
            if leave:
                self.assertIs(g.outcome.side, Side.FOX)
                self.assertEqual(g.outcome.winners, {0})
            else:
                self.assertIs(g.phase, Phase.DAY)
                execute(g, 0)
                g.resolve_night(attack=6, guards={6: 7, 7: 6}, depart=True)
                self.assertEqual(g.outcome.winners, {1, 2, 9})
