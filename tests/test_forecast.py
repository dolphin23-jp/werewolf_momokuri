"""Regression cases at the boundary between predictions and game rules."""

import unittest
from random import Random

from momokuri import Game, Move, Preference, Role, Rules, decide
from momokuri._forecast import Forecast
from momokuri.strategy import _rank
from tests.test_game import B, C, execute, swap


class ForecastTests(unittest.TestCase):
    def test_tie_resolved_yesterday_cannot_execute_a_dead_player_again(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        for voter, target in enumerate((3, 3, 4, 3, 3, 4, 4, 4, 5), 1):
            g.vote(voter, target)
        self.assertEqual(g.round, 2)
        execute(g, 4)
        for seed in range(10):
            forecast = Forecast(g.view(1), g.roles, seed)
            forecast.night(1, 5)
            self.assertFalse(forecast.previous)
            before = forecast.alive
            if forecast.ballot(1, None) is None:
                self.assertEqual(len(before - forecast.alive), 1)

    def test_impossible_revival_matches_skip_in_every_continuation(self):
        g = Game("C", roles=C, rules=Rules(revival_rate=0, first_revival_rate=0))
        g.resolve_night(divinations={4: 1})
        execute(g, 1)
        g.resolve_night(attack=3, divinations={4: 2}, guards={6: 4})
        execute(g, 8)
        d = decide(g.view(7), samples=12)
        self.assertIs(d.kind, Move.REVIVE)
        self.assertEqual({o.target for o in d.ranking}, {0, 1, 3, 8, None})
        self.assertEqual(len({(o.win, o.draw, o.team, o.loss) for o in d.ranking}), 1)

    def test_earlier_white_can_still_be_wolf_ally_but_cannot_be_fox(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 9})
        execute(g, 1)
        d = decide(g.view(4), samples=4)
        by_target = {o.target: o for o in d.ranking}
        self.assertIs(d.kind, Move.DIVINE)
        self.assertEqual(by_target[9].priority, 0)
        self.assertGreater(by_target[8].priority, by_target[9].priority)

    def test_fourth_round_draw_beats_faction_only_and_loss(self):
        results = {i: [p] * 10 for i, p in enumerate(Preference)}
        for expected in (Preference.WIN, Preference.DRAW, Preference.TEAM, Preference.LOSS):
            ranking, _ = _rank(results, {i: -i for i in results}, Random(56))
            self.assertEqual(ranking[0].target, int(expected))
            del results[int(expected)]

    def test_report_exposes_frequencies_and_actual_trials(self):
        g = Game("A", seed=42, requested=Role.SEER)
        report = decide(g.view(1), samples=6)
        self.assertIn(report.samples, (6, 12))
        self.assertEqual(report.target, report.ranking[0].target)
        self.assertEqual(len(report.ranking), 9)
        for option in report.ranking:
            rates = (option.win, option.draw, option.team, option.loss, option.unfinished)
            self.assertAlmostEqual(sum(rates), 1)
            for rate in rates:
                self.assertAlmostEqual(rate * report.samples, round(rate * report.samples))
