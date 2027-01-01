import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from examples import debate, evaluate_rebuttals as audit, spy
from examples.benchmark import _record
from momokuri import Claim, Phase, Role, infer, propose_rebuttal, vote_reasons
from tests.test_game import execute
from tests.test_rebuttal_replay import recorded_reply


class RebuttalEvaluationTests(unittest.TestCase):
    def test_each_third_party_hears_only_the_current_prefix(self):
        game = debate.position()
        game.claim(5, Claim(Role.SEER, 1, 2, False))
        game.challenge(3, vote_reasons(game.view().events)[0])
        game.rebut(1, propose_rebuttal(game.view(1)))
        game.nominate(7, 2, "席2を吊りたい。")
        while game.minutes > 15:
            game.speak(6, "考え中。")
        before = game.view(6)
        game.rebut(2, propose_rebuttal(game.view(2)))
        after = game.view(6)
        self.assertIs(after.phase, Phase.VOTING)
        execute(game, 1)
        game.resolve_night(attack=3)
        execute(game, 2)
        row = _record(game, 0, "talk")
        with patch.object(audit, "infer", wraps=infer) as observed:
            scores = audit.evaluate({"games": [row, {**row, "mode": "silent"}]})
        calls = [c.args[0] for c in observed.call_args_list]
        self.assertEqual([v for v in calls if v.seat == 6][-2:], [before, after])
        first, second = scores["exchanges"]
        self.assertEqual([e["seat"] for e in first["listeners"]], [2, 5, 6, 7, 9])
        self.assertEqual([e["seat"] for e in second["listeners"]], [1, 3, 5, 6, 9])
        self.assertEqual((second["questioner"], second["respondent"]), (7, 2))
        self.assertEqual(second["question"], "席2を吊りたい。")
        self.assertEqual(second["reply"], after.events[-1].text)
        data = scores["overall"]
        self.assertEqual(data, scores["summary"]["B"])
        self.assertEqual((data["games"], data["replies"], data["listeners"]), (1, 2, 10))
        self.assertEqual(data["increased"] + data["decreased"] + data["unchanged"], 10)
        for metric in ("wolf", "hostile"):
            for when in ("before", "after"):
                # Both respondents are wolves in this fixture.
                loss = sum((1 - p[metric][when]) ** 2 for x in (first, second) for p in x["listeners"])
                self.assertAlmostEqual(data[metric][when], loss / 10)

    def test_changed_roster_set_is_an_error_even_if_size_unchanged(self):
        row, _, _ = recorded_reply()
        calls = []

        def changed(view):
            belief = infer(view)
            calls.append(view)
            return belief if len(calls) == 1 else replace(belief, _possible=belief._possible << 1)

        with patch.object(audit, "infer", changed), self.assertRaisesRegex(ValueError, "seed=0.*配役"):
            audit.evaluate({"games": [row]})

    def test_no_replies_has_no_score(self):
        scores = audit.evaluate({"games": [_record(spy.play(True), 42, "talk")]})
        self.assertEqual(scores["exchanges"], [])
        self.assertIsNone(scores["overall"]["hostile"]["after"])
        json.dumps(scores, allow_nan=False)
