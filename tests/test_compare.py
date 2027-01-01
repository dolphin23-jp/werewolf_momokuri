import json
import unittest
from copy import deepcopy

from examples import spy
from examples.benchmark import _record
from examples.compare import compare
from momokuri import Claim, Game, Role
from tests.test_game import execute


def last_wolf():
    game = Game("F", roles=spy.ROLES, seed=42)
    game.resolve_night(divinations={4: 1})
    for _ in range(2):
        game.claim(1, Claim(Role.SEER, 1, 2, False))
        game.claim(2, Claim(Role.SEER, 1, 1, True))
    execute(game, 1)
    game.resolve_night(attack=3, divinations={4: 2}, guards={6: 7, 7: 6})
    execute(game, 2)
    return game


def benchmark(*games):
    return {
        "config": {"variants": ["F"], "seed": 42, "games_per_variant": len(games), "samples": 8},
        "games": [
            _record(game, seed, mode)
            for seed, talk in enumerate(games, 42)
            for mode, game in (("silent", spy.play(False)), ("talk", talk))
        ],
    }


class ComparisonTests(unittest.TestCase):
    def test_role_pairs_follow_individual_winners_and_first_seat(self):
        old = benchmark(spy.play(True), spy.play(False))
        new = benchmark(spy.play(False), spy.play(True))
        new["games"].reverse()
        result = compare(old, new, roles=True)["summary"]["F"]["role_pairs"]
        self.assertEqual(result["spy"], {"old": 1, "new": 1, "total": 2, "first": 0,
                                         "gained": [{"seed": 42, "seat": 9}],
                                         "lost": [{"seed": 43, "seat": 9}]})
        self.assertEqual(result["fox"]["first"], 2)
        self.assertEqual(result["wolf"]["total"], 4)
        self.assertEqual(len(result["wolf"]["gained"]), 2)
        self.assertEqual(sum(x["total"] for x in result.values()), 20)
        old["games"][1]["winners"] = [9, 9]
        with self.assertRaises(ValueError):
            compare(old, new, roles=True)

    def test_align_by_seed_and_separate_fox_wins(self):
        old = benchmark(last_wolf(), spy.play(True), last_wolf())
        new = benchmark(spy.play(True), spy.play(False), last_wolf())
        new["games"].reverse()
        result = compare(old, new)["summary"]["F"]
        self.assertEqual(result["side_flip_seeds"], [43])
        self.assertEqual(result["old"]["sides"]["fox"], 3)
        self.assertEqual(result["new"]["sides"]["wolves"], 1)
        self.assertEqual(result["old"]["fox_last_wolf"]["seeds"], [42, 44])
        self.assertEqual(result["new"]["fox_last_wolf"]["seeds"], [44])
        self.assertEqual(result["new"]["fox_other"]["seeds"], [42])
        for metric in ("partner_white", "partner_black", "partner_vote", "partner_execution_vote"):
            self.assertEqual(result["new"][metric], {"count": 1, "seeds": [44]})
        silent = compare(old, new, mode="silent")["summary"]["F"]
        self.assertEqual(silent["old"], silent["new"])
        self.assertEqual(silent["new"]["partner_black"]["count"], 0)

    def test_ignore_non_wolves_other_roles_and_withdrawals(self):
        report = benchmark(spy.play(True))
        row = report["games"][1]
        row["claims"] = [
            {"actor": actor, "target": target, "role": role, "retract": retract, "is_wolf": True}
            for actor, target, role, retract in (
                (4, 1, "seer", False), (1, 4, "seer", False), (1, 2, "medium", False),
                (1, 2, "seer", True), (1, 1, "seer", False),
            )
        ]
        ballot = row["ballots"][0]
        ballot["votes"] = [(i, 2 if i == 1 else target) for i, target in ballot["votes"]]
        result = compare(report, report)["summary"]["F"]["old"]
        self.assertEqual(result["partner_black"]["count"], 0)
        self.assertEqual(result["partner_vote"]["count"], 1)
        self.assertEqual(result["partner_execution_vote"]["count"], 0)

    def test_invalid_pair_is_rejected(self):
        old = json.loads(json.dumps(benchmark(last_wolf())))
        for case in ("samples", "seed", "roles", "missing", "duplicate", "mode"):
            new = deepcopy(old)
            rows = new["games"]
            if case == "samples":
                new["config"]["samples"] += 1
            elif case == "seed":
                new["config"]["seed"] += 1
                for row in rows:
                    row["seed"] += 1
            elif case == "roles":
                roles = rows[1]["roles"]
                roles[3], roles[5] = roles[5], roles[3]
            elif case == "missing":
                rows.pop()
            elif case == "duplicate":
                rows.append(rows[1])
            else:
                rows[1]["mode"] = "silent"
            with self.subTest(case=case), self.assertRaises(ValueError):
                compare(old, new)
