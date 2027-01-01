"""Check possible dawns against exhaustive legal orders on small boards."""

import unittest
from itertools import combinations, product
from random import Random

from momokuri import Ability, Action, Dawn, Role as R, Rules
from momokuri._constraints import night_mask
from momokuri._rosters import index
from momokuri.night import resolve


class NightInferenceTests(unittest.TestCase):
    def check_board(self, variant, roles, night, seats, *, attack=None):
        alive = frozenset(seats)
        idx = index(variant)
        roster = idx.all
        for i, role in enumerate(roles):
            roster &= idx.mask(i, role)
        self.assertEqual(roster.bit_count(), 1)

        # Public observer unless the wolf's private attack is specified.
        seat, orders = None, {}
        attacks = [0] if night == 1 else [i for i in alive if roles[i] is not R.WOLF]
        if attack is not None:
            seat = next(i for i in alive if roles[i] is R.WOLF)
            orders[Ability.ATTACK] = Action(night, Ability.ATTACK, attack)
            attacks = [attack]

        def targets(role):
            actors = [i for i in alive if roles[i] is role]
            for choices in product(*(alive - {i} for i in actors)):
                yield dict(zip(actors, choices))

        # A guaranteed revival plus skipping covers both public outcomes.
        rules = Rules(revival_rate=1, first_revival_rate=1)
        rng = Random(0)
        guards = targets(R.HUNTER) if night >= 2 else [{}]
        revivals = [None]
        if variant == "C" and night >= 3:
            revivals.extend(set(range(10)) - alive)
        departures = [False, True] if variant == "F" else [False]
        expected = set()
        for victim, reads, protects, revive, leave in product(
            attacks, targets(R.SEER), guards, revivals, departures
        ):
            report = resolve(
                roles, alive, night, rules, rng, attack=victim, divinations=reads,
                guards=protects, revive=revive, depart=leave,
            )
            missing = {i for i, _ in report.deaths}
            if report.departed is not None:
                missing.add(report.departed)
            expected.add(Dawn(night + 1, tuple(sorted(missing)), report.revived))

        actual = set()
        for n in range(4 if variant == "F" else 3):
            for missing, revived in product(combinations(sorted(alive), n), revivals):
                dawn = Dawn(night + 1, missing, revived)
                if night_mask(idx, variant, alive, dawn, orders, seat, rules) & roster:
                    actual.add(dawn)
        self.assertEqual(actual, expected)

    def test_first_victim_is_seer_or_fox(self):
        roles = (R.SEER, R.WOLF, R.WOLF, R.SEER, R.FOX, R.HUNTER,
                 R.MADMAN, R.VILLAGER, R.VILLAGER, R.BAT)
        self.check_board("A", roles, 1, range(10))
        self.check_board("A", (R.FOX, *roles[1:4], R.SEER, *roles[5:]), 1, range(10))

    def test_known_attack_on_noble(self):
        roles = (R.MADMAN, R.WOLF, R.WOLF, R.NOBLE, R.SLAVE, R.VILLAGER,
                 R.SEER, R.MEDIUM, R.VILLAGER, R.VILLAGER)
        self.check_board("B", roles, 4, (1, 3, 4, 5), attack=3)

    def test_magician_can_die_while_reviving_a_wolf_or_fox(self):
        roles = (R.VILLAGER, R.WOLF, R.WOLF, R.MAGICIAN, R.HUNTER, R.SEER,
                 R.FOX, R.MADMAN, R.VILLAGER, R.MEDIUM)
        self.check_board("C", roles, 4, (1, 3, 4, 5))

    def test_departure_curse_and_hunter_self_protection_limit(self):
        roles = (R.VILLAGER, R.WOLF, R.WOLF, R.SEER, R.HUNTER, R.HUNTER,
                 R.FOX, R.SPY, R.VILLAGER, R.MEDIUM)
        self.check_board("F", roles, 3, (1, 3, 4, 5, 6, 7))
        self.check_board("F", roles, 3, (1, 3, 4, 5, 6, 7), attack=4)
        self.check_board("F", roles, 4, (1, 3, 4, 6, 7), attack=4)
