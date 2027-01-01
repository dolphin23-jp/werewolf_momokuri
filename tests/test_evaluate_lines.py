import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from examples import evaluate_lines as audit
from examples.benchmark import _record
from momokuri import Game, Phase, Tactic, Whisper, propose_plan
from tests.test_evaluate_discussion import opening
from tests.test_game import B, execute, swap


def feud(first_execution=2):
    game = Game("B", roles=swap(B, 0, 3), seed=42)
    game.whisper(1, "お互いを疑おう。", play=Tactic.FEUD)
    game.resolve_night(divinations={4: 2})
    for seat in (1, 2):
        plan = propose_plan(game.view(seat))
        game.nominate(seat, plan.target, plan.text)
    execute(game, first_execution)
    game.resolve_night(attack=3, divinations={4: 1})
    if first_execution != 2:
        plan = propose_plan(game.view(3))
        game.nominate(3, plan.target, plan.text, cites=plan.cites)
        execute(game, 2)
        game.resolve_night(attack=4, divinations={4: 5})
    execute(game, 1)
    return json.loads(json.dumps(_record(game, 42, "talk")))


class LineAuditTests(unittest.TestCase):
    def test_paired_predictions_and_mutual_feud(self):
        seen = []

        def predict(view, *, use_lines=True):
            self.assertEqual((view.phase, view.round, view.own_vote), (Phase.VOTING, 1, None))
            self.assertFalse(any(isinstance(e, Whisper) for e in view.private))
            if use_lines:
                self.assertIs(seen[-1], view)
            else:
                seen.append(view)
            weights = (0.25, 0.25, 0.5) if use_lines else (0.4, 0.4, 0.2)
            pairs = dict(zip([(1, 2), (1, 6), (2, 6)], weights))
            read = SimpleNamespace(pair=(1, 2), kind=SimpleNamespace(value="distance"),
                                   points=-1, reason="互いの投票先に注目。")
            return SimpleNamespace(_possible=7, wolf_pairs=lambda: pairs, lines=(read,) if use_lines else ())

        row = feud()
        with patch.object(audit, "infer", side_effect=predict):
            result = audit.evaluate({"games": [row, {**row, "mode": "silent"}]})
        # Seat 9 takes the attack for the noble in seat 3.
        self.assertEqual([v.seat for v in seen], [3, 4, 5, 7, 8, 9, 3, 4, 5, 7, 8])
        game, = json.loads(json.dumps(result))["games"]
        self.assertEqual(game["wolves"], [1, 2])
        self.assertEqual(len(game["observations"]), 11)
        self.assertEqual(game["observations"][0], {
            "day": 2, "seat": 3, "before": 0.4, "after": 0.25,
            "reads": [{"pair": [1, 2], "kind": "distance", "points": -1, "reason": "互いの投票先に注目。"}],
        })
        self.assertEqual(game["utterances"], [])
        self.assertEqual(game["mutual_feud_days"], 1)
        self.assertEqual(game["read_kinds"]["distance"], {"observations": 11, "true_pair": 11, "positive": 0})
        tactics = game["by_tactic"]["feud"]
        self.assertEqual((tactics["proposals"], tactics["first_vote_honored"]), (2, 2))
        self.assertEqual((tactics["days"], tactics["partner_executed_days"]), (1, 1))
        pairs = result["summary"]["B"]["pairs"]
        self.assertEqual(pairs["observations"], 11)
        self.assertEqual((pairs["top"]["before"], pairs["top"]["after"]), (1, 0))
        self.assertAlmostEqual(pairs["brier"]["before"], 0.56)
        self.assertAlmostEqual(pairs["probability"]["delta"], -0.15)
        last = result["overall"]["last_wolf"]
        self.assertEqual(last["observations"], 5)
        self.assertAlmostEqual(last["probability"]["after"], 0.5)  # No conditioning on seat 2.

    def test_inference_cannot_change_legal_rosters(self):
        row = feud()
        with patch.object(audit, "infer", side_effect=[SimpleNamespace(_possible=n) for n in (3, 5)]):
            with self.assertRaisesRegex(ValueError, "seed=42.*可能な配役"):
                audit.evaluate({"games": [row]})

    def test_no_bat_no_runoff_and_no_last_wolf(self):
        _, row = opening()
        stats = audit.evaluate({"games": [row]})["overall"]
        self.assertEqual(stats["pairs"]["observations"], 5)
        self.assertIsNone(stats["last_wolf"]["top"]["after"])

    def test_duplicate_first_ballot_is_rejected(self):
        _, row = opening()
        row["ballots"][1]["round"] = 1
        with self.assertRaises(ValueError):
            audit.evaluate({"games": [row]})

    def test_real_feud_without_partner_votes_lifts_true_pair(self):
        row = feud(first_execution=8)
        result = audit.evaluate({"games": [row]})
        stats = result["overall"]
        self.assertEqual(result["games"][0]["utterances"], [
            {"day": 3, "actor": 3, "line": "feud", "target": row["nominations"][-1]["target"],
             "text": row["speech_order"][-1][4]},
        ])
        self.assertEqual(stats["by_tactic"]["feud"]["voted_partner"], 0)
        self.assertGreater(stats["read_kinds"]["feud"]["true_pair"], 0)
        self.assertGreater(stats["with_lines"]["probability"]["delta"], 0)
        self.assertLess(stats["pairs"]["brier"]["delta"], 0)
