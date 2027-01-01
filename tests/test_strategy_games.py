import unittest
from unittest.mock import patch

from examples import strategy
from momokuri import Ballot, Dawn, Move, Phase, decide


class StrategyGameTests(unittest.TestCase):
    def test_all_ai_games(self):
        for variant in "ABCF":
            with self.subTest(variant=variant):
                attacks = {}

                def observe(view, **kwargs):
                    self.assertIn(view.seat, view.alive)
                    self.assertIsNone(view.own_vote)
                    choice = decide(view, **kwargs)
                    if choice is not None and choice.kind is Move.ATTACK:
                        attacks.setdefault(view.day, {})[view.seat] = choice.target
                    return choice

                with patch.object(strategy, "decide", observe):
                    review = []
                    game = strategy.play(variant, samples=3, review=1, log=review, talk=False)
                if review:
                    self.assertTrue(any(line.startswith("◎") for line in review))
                    self.assertIn("判断基準", review[0])
                self.assertIs(game.phase, Phase.ENDED)
                for night, proposed in attacks.items():
                    self.assertEqual(game.reports[night - 1].attack, proposed[min(proposed)])

                public = game.view()
                self.assertIsInstance(public.events[0], Dawn)
                self.assertTrue(any(isinstance(e, Ballot) for e in public.events))
                for detail in (False, True):
                    lines = list(strategy.public_log(public, detail=detail))
                    self.assertEqual(len(lines), len(public.events) + 1)
                    self.assertFalse(any("判断基準" in line for line in lines))
                    self.assertTrue(lines[-1].startswith("終局"))
                    self.assertEqual(any("→" in line for line in lines), detail)
