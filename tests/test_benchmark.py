import json
import unittest
from unittest.mock import call, patch

from examples import benchmark, spy
from momokuri import Claim, Game, Role, Rules
from tests.test_game import execute


def draw_with_claims(roles=spy.ROLES):
    game = Game("F", seed=42, roles=roles)
    game.resolve_night(divinations={4: 1})
    game.claim(4, Claim(Role.SEER))
    game.claim(4, Claim(Role.SEER, 1, 1, True))
    game.claim(1, Claim(Role.SEER, 1, 2, False))
    game.claim(1, Claim(Role.SEER, retract=True))
    for _ in range(4):
        for seat in range(10):
            game.vote(seat, (seat + 1) % 10)
    return game


class BenchmarkTests(unittest.TestCase):
    def test_paired_rates_and_replay_data(self):
        with patch.object(benchmark, "play", side_effect=[
            spy.play(True), draw_with_claims(), spy.play(False), spy.play(False),
        ]) as play:
            report = benchmark.run("F", games=2, seed=42, samples=3)
        self.assertEqual(play.call_args_list, [
            call("F", seed=seed, samples=3, talk=talk)
            for seed in (42, 43) for talk in (False, True)
        ])
        data = json.loads(json.dumps(report, allow_nan=False))
        result = data["summary"]["F"]
        self.assertEqual(result["paired"]["side_flip_seeds"], [42])
        self.assertEqual(result["paired"]["winners_flips"]["rate"], 0.5)
        silent, talk = result["silent"], result["talk"]
        self.assertEqual(silent["role_wins"]["wolf"], {"count": 2, "total": 4, "rate": 0.5})
        self.assertEqual(silent["role_wins"]["fox"]["rate"], 0.5)  # seat zero
        self.assertEqual(silent["spy_departures"]["rate"], 1)
        self.assertIsNone(silent["bluff_share"]["rate"])
        self.assertEqual(talk["sides"]["draw"]["rate"], 0.5)
        self.assertEqual((talk["co"], talk["bluffs"]), (2, 1))
        self.assertEqual(talk["games_with_bluffs"]["rate"], 0.5)
        self.assertEqual(data["games"][0]["winners"], [0])
        self.assertEqual(len(data["games"][1]["claims"]), 4)
        self.assertEqual(len(data["games"][1]["ballots"]), 4)

    def test_revival_denominator_includes_seat_zero_attempts(self):
        roles = (Role.VILLAGER, Role.WOLF, Role.WOLF, Role.VILLAGER, Role.SEER,
                 Role.MEDIUM, Role.HUNTER, Role.MAGICIAN, Role.MADMAN, Role.FOX)
        game = Game("C", roles=roles, seed=42, rules=Rules(first_revival_rate=1))
        game.resolve_night(divinations={4: 1})
        execute(game, 1)
        game.resolve_night(attack=5, divinations={4: 9}, guards={6: 4})
        execute(game, 8)
        game.resolve_night(attack=7, divinations={4: 2}, guards={6: 4}, revive=0)
        execute(game, 2)
        with patch.object(benchmark, "play", return_value=game):
            summary = benchmark.run("C")["summary"]["C"]["silent"]
        self.assertEqual(summary["revivals"], {"count": 1, "total": 1, "rate": 1})

    def test_pair_must_match_and_failures_identify_the_seed(self):
        roles = list(spy.ROLES)
        roles[3], roles[5] = roles[5], roles[3]
        with patch.object(benchmark, "play", side_effect=[spy.play(True), draw_with_claims(tuple(roles))]):
            with self.assertRaisesRegex(RuntimeError, "F seed=42.*配役"):
                benchmark.run("F", seed=42)
        with patch.object(benchmark, "play", side_effect=ValueError("invalid")):
            with self.assertRaisesRegex(RuntimeError, "F seed=42 mode=silent"):
                benchmark.run("F", seed=42)
