import json
import unittest
from unittest.mock import Mock, patch

from examples import debate, evaluate_votes, spy
from examples.benchmark import _record
from momokuri import Ballot, Phase, Role, Speech, vote_reasons
from tests.test_game import execute


class VoteEvaluationTests(unittest.TestCase):
    def test_paired_public_views_only_and_living_seat_weighting(self):
        row = _record(spy.play(False), 42, "talk")
        row["claims"] = [dict(day=2, actor=4, role="seer", night=1, target=1,
                              is_wolf=True, retract=False)]
        row["nominations"] = [dict(day=3, actor=1, target=4)]
        report = {"games": [row, {**row, "mode": "silent"}]}

        def predict(view, *, use_votes, use_intents, use_lines):
            self.assertFalse(use_lines)
            self.assertFalse(use_intents)
            belief = Mock()
            assumed = Role.WOLF if use_votes else Role.VILLAGER
            belief.distribution.return_value = {r: float(r is assumed) for r in Role}
            return belief

        with patch.object(evaluate_votes, "infer", side_effect=predict) as infer:
            scores = evaluate_votes.evaluate(report)
        calls = infer.call_args_list
        self.assertEqual(len(calls), 4)
        for day, (before, after) in enumerate(zip(calls[::2], calls[1::2]), 3):
            view = before.args[0]
            self.assertIs(view, after.args[0])
            self.assertEqual(before.kwargs, {"use_votes": False, "use_intents": False, "use_lines": False})
            self.assertEqual(after.kwargs, {"use_votes": True, "use_intents": False, "use_lines": False})
            self.assertEqual((view.phase, view.day), (Phase.DAY, day))
            self.assertEqual((view.seat, view.known_roles, view.private, view.outcome), (None, (), (), None))
            self.assertTrue(all(e.day < day for e in view.events if isinstance(e, Ballot)))
            speeches = [e for e in view.events if isinstance(e, Speech)]
            self.assertIs(speeches[0].claim.role, Role.SEER)
            self.assertEqual(speeches[1].nomination, 4)

        data = scores["summary"]["F"]
        self.assertEqual(scores["overall"], data)
        self.assertEqual((data["games"], data["snapshots"], data["predictions"]), (1, 2, 14))
        self.assertEqual(data["wolf"]["before"], 4 / 14)
        self.assertEqual(data["wolf"]["after"], 10 / 14)
        self.assertEqual(data["fox"]["before"], 2 / 14)
        self.assertEqual(data["hostile"]["before"], 8 / 14)
        self.assertEqual(data["hostile"]["after"], 6 / 14)

    def test_replay_rejects_invented_citation(self):
        game = debate.position()
        game.challenge(3, vote_reasons(game.view().events)[0])
        execute(game, 1)
        game.resolve_night(attack=3)
        execute(game, 2)
        row = _record(game, 0, "talk")
        report = json.loads(json.dumps({"games": [row]}))
        self.assertEqual(evaluate_votes.evaluate(report)["overall"]["games"], 1)
        report["games"][0]["arguments"][0]["reason"]["target"] = 7
        with self.assertRaisesRegex(ValueError, "seed=0"):
            evaluate_votes.evaluate(report)

    def test_no_leak_on_ending_dawn(self):
        row = _record(spy.play(True), 42, "talk")
        scores = evaluate_votes.evaluate(json.loads(json.dumps({"games": [row]})))["overall"]
        self.assertEqual((scores["snapshots"], scores["predictions"]), (1, 8))
        for key in evaluate_votes.TARGETS:
            self.assertTrue(0 <= scores[key]["after"] <= 1)
        row["alive"] = []
        with self.assertRaisesRegex(ValueError, "F seed=42"):
            evaluate_votes.evaluate({"games": [row]})
