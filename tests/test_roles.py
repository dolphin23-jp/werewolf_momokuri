import unittest
from collections import Counter
from random import Random

from momokuri.roles import Role, deal, validate_roster


COUNTS = {
    "A": dict(villager=2, wolf=2, seer=2, madman=1, hunter=1, fox=1, bat=1),
    "B": dict(villager=3, wolf=2, seer=1, medium=1, madman=1, noble=1, slave=1),
    "C": dict(villager=2, wolf=2, seer=1, medium=1, madman=1, hunter=1, fox=1, magician=1),
    "F": dict(villager=2, wolf=2, seer=1, medium=1, hunter=2, fox=1, madman=1),
}


class RoleTests(unittest.TestCase):
    def check_deal(self, variant, roles):
        self.assertIsInstance(roles, tuple)
        self.assertTrue(all(isinstance(r, Role) for r in roles))
        self.assertIsNot(roles[0], Role.WOLF)
        expected = COUNTS[variant].copy()
        if variant == "F" and Role.SPY in roles:
            expected["spy"] = expected.pop("madman")
        self.assertEqual(Counter(r.value for r in roles), expected)
        validate_roster(variant, roles)

    def test_counts_and_all_eligible_first_victims(self):
        for variant, counts in COUNTS.items():
            firsts = set()
            for seed in range(256):
                roles = deal(variant, Random(seed))
                self.check_deal(variant, roles)
                firsts.add(roles[0].value)
            eligible = set(counts) - {"wolf"}
            if variant == "F":
                eligible.add("spy")
            self.assertEqual(firsts, eligible)

    def test_requests_at_all_playable_seats(self):
        for variant, counts in COUNTS.items():
            for role in Role:
                with self.subTest(variant=variant, role=role):
                    if role.value not in counts and not (variant == "F" and role is Role.SPY):
                        with self.assertRaises(ValueError):
                            deal(variant, Random(0), requested=role)
                        continue
                    for seat in range(1, 10):
                        for seed in range(5):
                            roles = deal(variant, Random(seed), requested=role, seat=seat)
                            self.assertIs(roles[seat], role)
                            self.check_deal(variant, roles)

    def test_first_victim_weights_after_reserving_a_seer(self):
        rng = Random(42)
        firsts = Counter(deal("A", rng, requested=Role.SEER)[0] for _ in range(3500))
        # Seven eligible cards remain, including two villagers and one seer.
        self.assertAlmostEqual(firsts[Role.VILLAGER] / 3500, 2 / 7, delta=0.03)
        self.assertAlmostEqual(firsts[Role.SEER] / 3500, 1 / 7, delta=0.03)

    def test_f_slot_probability_and_overrides(self):
        for rate, default, forced in [(0, Role.MADMAN, Role.SPY), (1, Role.SPY, Role.MADMAN)]:
            for request in (None, Role.HUNTER, forced):
                roles = deal("F", Random(1), requested=request, spy_rate=rate)
                self.check_deal("F", roles)
                self.assertIn(forced if request is forced else default, roles)
        rng = Random(7)
        spies = sum(Role.SPY in deal("F", rng, spy_rate=0.25) for _ in range(2000))
        self.assertAlmostEqual(spies / 2000, 0.25, delta=0.04)

    def test_reject_bad_deal_inputs(self):
        for key, values in {
            "variant": ("a", "D", "AB", None, True, []),
            "rng": (None, True, 42),
            "requested": ("wolf", False, 0, []),
            "seat": (0, 10, -1, True, 1.0, "2", None),
            "spy_rate": (-0.01, 1.01, True, float("nan"), float("inf"), "0.5", None),
        }.items():
            for value in values:
                args = {"variant": "F", "rng": Random(1), key: value}
                with self.subTest(**{key: value}), self.assertRaises(ValueError):
                    deal(**args)

    def test_reject_bad_rosters(self):
        roles = deal("F", Random(1), requested=Role.WOLF, spy_rate=1)
        for invalid in (
            (), None, list(roles), roles[:-1], roles + (Role.VILLAGER,),
            (roles[0].value,) + roles[1:], (False,) + roles[1:],
            (roles[1], roles[0]) + roles[2:],
            tuple(Role.MADMAN if r is Role.SEER else r for r in roles),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_roster("F", invalid)
        for variant in ("C", "D", None, []):
            with self.assertRaises(ValueError):
                validate_roster(variant, roles)
