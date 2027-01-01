import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from examples import evaluate_discussion, evaluate_intents as audit
from examples.benchmark import _record
from momokuri import Ballot, Game, Phase, Plan, Tactic
from momokuri.intents import IntentKind
from tests.test_evaluate_discussion import opening
from tests.test_game import B, execute, swap


class IntentAuditTests(unittest.TestCase):
    def test_only_living_village_observers_before_the_first_ballot(self):
        _, row = opening()  # Fox in seat 0 survives, bat in 9, proposer in 3.
        result = audit.evaluate({"games": [row, {**row, "mode": "silent"}]})
        self.assertEqual(result["overall"]["games"], 1)
        line, = result["proposals"]
        self.assertEqual([o["seat"] for o in line["observers"]], [4, 5, 6, 8])
        self.assertEqual(result["overall"]["observer_pairs"], 4)  # No repeat on runoffs.
        del row["discussion_version"]
        with self.assertRaisesRegex(ValueError, "seed=42.*discussion_version"):
            audit.evaluate({"games": [row]})

    def test_deduplication_false_suspicion_and_missed_tactic(self):
        game = Game("B", roles=swap(B, 0, 3), seed=42)
        game.resolve_night(divinations={4: 2})
        plans = []
        for actor, target, tactic in ((1, 4, Tactic.DEFEND), (6, 4, Tactic.SPLIT),
                                      (4, 2, None), (3, 2, None)):
            plans.append(Plan(target, f"席{target}を推す。", tactic=tactic, focus=2 if tactic else None))
            game.nominate(actor, target, plans[-1].text)
        execute(game, 2)
        game.resolve_night(attack=3, divinations={4: 1})
        execute(game, 1)
        row = json.loads(json.dumps(_record(game, 42, "talk")))

        def read(actor, target, kind, points=1, day=2):
            return SimpleNamespace(day=day, actor=actor, target=target, kind=IntentKind(kind),
                                   points=points, focus=2)

        def predict(view, *, use_intents=True):
            self.assertEqual((view.day, view.phase, view.own_vote), (2, Phase.VOTING, None))
            self.assertFalse(any(isinstance(e, Ballot) for e in view.events))
            self.assertNotIn(1, dict(view.known_roles))
            return SimpleNamespace(_possible=7, hostility=lambda actor: 0.5 if use_intents else 0.2,
                                   intents=(read(1, 4, "defend"), read(3, 2, "steer"),
                                            read(6, 4, "steer", 0), read(6, 4, "steer", day=1),
                                            read(4, 2, "bus", -1), read(4, 5, "bus")))

        with patch.object(audit, "infer", side_effect=predict), \
                patch.object(evaluate_discussion, "propose_plan", side_effect=plans):
            result = audit.evaluate({"games": [row]})
        stats = result["summary"]["B"]
        self.assertEqual((stats["proposals"], stats["observer_days"], stats["observer_pairs"]), (4, 6, 22))
        self.assertEqual((stats["positive_pairs"], stats["flagged"]["proposals"]), (11, 2))
        self.assertEqual(stats["flagged"]["hostile"], 1)
        self.assertAlmostEqual(stats["hostile_brier"]["before"], (12 * 0.8**2 + 10 * 0.2**2) / 22)
        self.assertAlmostEqual(stats["hostile_brier"]["after"], 0.25)
        self.assertEqual(stats["by_kind"]["defend"]["actual_tactics"], {"defend": 1})
        self.assertEqual(stats["by_kind"]["steer"]["non_hostile"], 1)
        self.assertEqual(stats["missed_hostiles"]["actual_tactics"], {"split": 1})
        self.assertEqual((stats["matched_tactics"], stats["missed_tactics"], stats["false_suspicions"]), (1, 1, 1))
        self.assertEqual([p["kinds"] for p in result["proposals"]], [["defend"], [], [], ["steer"]])
        self.assertEqual([p["status"] for p in result["proposals"]],
                         ["detected_hostile", "missed_hostile", "clear", "false_suspicion"])

    def test_unobserved_is_not_a_miss_and_mixed_guesses_count_once(self):
        base = dict(variant="A", seed=5, day=4, hostile=True, tactic="defend")
        mixed = [dict(seat=4, before=0.3, after=0.5, reads=[dict(kind="defend")]), dict(seat=5, before=0.3, after=0.5, reads=[dict(kind="steer")])]
        stats = audit._summary(1, [
            dict(base, observers=[], kinds=[], status="unobserved", matched=None),
            dict(base, observers=mixed, kinds=["defend", "steer"], status="detected_hostile", matched=True),
        ])
        self.assertEqual((stats["unobserved"], stats["missed_tactics"], stats["flagged"]["proposals"]), (1, 0, 1))
        self.assertEqual(stats["by_kind"]["steer"]["matched"], 0)
        self.assertEqual(stats["by_kind"]["defend"]["matched"], 1)
