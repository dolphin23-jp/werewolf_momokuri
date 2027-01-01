import unittest
from collections import Counter
from random import Random

from momokuri._rosters import index
from momokuri.roles import Role, _roster, deal, validate_roster


# 10! / product of role multiplicity factorials, times 8/10 for seat zero.
# F includes two equally large sets, one for each possible final card.
SIZES = {"A": 362880, "B": 241920, "C": 725760, "F": 725760}


def matching_worlds(table, roles):
    bits = table.all
    for seat, role in enumerate(roles):
        bits &= table.mask(seat, role)
    return bits


class RosterIndexTests(unittest.TestCase):
    def test_world_counts_and_role_partitions(self):
        for variant, size in SIZES.items():
            table = index(variant)
            self.assertIs(index(variant), table)
            self.assertEqual(table.all, (1 << size) - 1)
            self.assertEqual(table.spy.bit_count(), size // 2 if variant == "F" else 0)
            self.assertEqual(table.mask(0, Role.WOLF), 0)
            for seat in range(10):
                seen = 0
                for role in Role:
                    bits = table.mask(seat, role)
                    self.assertFalse(seen & bits)
                    seen |= bits
                self.assertEqual(seen, table.all)

    def test_multiplicities_and_first_seat_constraint(self):
        for variant in SIZES:
            table = index(variant)
            for spy, worlds in [(True, table.spy), (False, table.all ^ table.spy)]:
                counts = Counter(_roster(variant, spy))
                size = worlds.bit_count()
                for role in Role:
                    total = counts[role] * size
                    first = 0 if role is Role.WOLF else total // 8
                    for seat in range(10):
                        expected = first if seat == 0 else (total - first) // 9
                        actual = (table.mask(seat, role) & worlds).bit_count()
                        self.assertEqual(actual, expected, (variant, spy, seat, role))

    def test_bit_to_roster_round_trip_including_block_boundaries(self):
        rng = Random(13)
        for variant, size in SIZES.items():
            table = index(variant)
            edges = [0, size // 2 - 1, size // 2, size - 1]
            for i in edges + rng.sample(range(size), 32):
                roles = table.roster(i)
                validate_roster(variant, roles)
                self.assertEqual(matching_worlds(table, roles), 1 << i)
                self.assertEqual(bool(table.spy & (1 << i)), Role.SPY in roles)

    def test_independent_deals_match_exactly_one_bit(self):
        rng = Random(25)
        for variant in SIZES:
            table = index(variant)
            for _ in range(32):
                roles = deal(variant, rng)
                bits = matching_worlds(table, roles)
                self.assertEqual(bits.bit_count(), 1)
                self.assertEqual(table.roster(bits.bit_length() - 1), roles)

    def test_invalid_indices(self):
        with self.assertRaises(ValueError):
            index("D")
        table = index("A")
        for i in (-1, SIZES["A"], 1.0, True):
            with self.assertRaises(ValueError):
                table.roster(i)
        for seat in (-1, 10, True):
            with self.assertRaises(ValueError):
                table.mask(seat, Role.WOLF)
