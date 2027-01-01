import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from examples import evaluate_discussion as audit, spy
from examples.benchmark import _record
from momokuri import Claim, Game, ReasonKind, Role, VoteReason, propose_plan, vote_reasons
from momokuri._plan import Plan, Tactic
from tests.test_game import A, B, execute, swap


def opening():
    game = Game("A", roles=A, seed=42)
    game.resolve_night(divinations={4: 1, 5: 2})
    plan = propose_plan(game.view(3))
    game.nominate(3, plan.target, plan.text)
    # The first vote matches, the three runoffs do not.
    for shift in (7, 1, 1, 1):
        for voter in range(10):
            game.vote(voter, (voter + shift) % 10)
    return plan, json.loads(json.dumps(_record(game, 42, "talk")))


class DiscussionTests(unittest.TestCase):
    def test_tactics_and_public_endorsement_replay_together(self):
        game = Game("B", roles=swap(B, 0, 3), seed=42)
        game.resolve_night(divinations={4: 2})
        game.claim(4, Claim(Role.SEER, 1, 2, True))
        for seat in (1, 6, 4, 3):
            plan = propose_plan(game.view(seat))
            game.nominate(seat, plan.target, plan.text, trust=plan.trust)
        self.assertEqual(game.view().events[-1].trust, 4)
        execute(game, 2)
        game.resolve_night(attack=3, divinations={4: 1})
        execute(game, 1)
        row = json.loads(json.dumps(_record(game, 42, "talk")))
        stats = audit.evaluate({"games": [row]})["summary"]["B"]
        self.assertEqual(stats["tactics_by_role"], {"wolf": 1, "madman": 1})
        self.assertEqual(stats["first_vote_honored"]["rate"], 0.5)

    def test_first_vote_and_games_without_proposals(self):
        plan, row = opening()
        self.assertEqual(plan.target, 0)
        empty = _record(spy.play(False), 43, "talk")
        result = audit.evaluate({"games": [row, empty, {**row, "mode": "silent"}]})
        self.assertEqual(result["overall"]["games"], 2)
        self.assertEqual(result["overall"]["first_vote_honored"]["rate"], 1)
        self.assertIsNone(result["summary"]["F"]["first_vote_honored"]["rate"])
        self.assertEqual(result["lines"][0]["first_vote"], 0)
        self.assertIsNone(result["lines"][0]["executed"])

    def test_each_public_field_must_match_and_legacy_logs_are_rejected(self):
        plan, row = opening()
        changes = (dict(target=1), dict(text="違う文面"), dict(trust=1),
                   dict(reason=VoteReason(ReasonKind.MISMATCH, 2, 1, 1, 2, 3)))
        for change in changes:
            with self.subTest(change=change), patch.object(audit, "propose_plan", return_value=replace(plan, **change)):
                with self.assertRaisesRegex(ValueError, "seed=42.*席3"):
                    audit.evaluate({"games": [row]})
        del row["discussion_version"]
        with self.assertRaisesRegex(ValueError, "discussion_version"):
            audit.evaluate({"games": [row]})

    def test_private_plans_are_reconstructed_from_the_original_actor_views(self):
        game = Game("B", roles=swap(B, 0, 3), seed=0)
        game.resolve_night(divinations={4: 1})
        plans, views = [], []

        def post(actor, target, previous=None):
            views.append(game.view(actor))
            tactic = Tactic.SPLIT if actor == 6 else Tactic.DEFEND
            plans.append(Plan(target, f"席{target}を推す。", tactic=tactic, focus=2, previous=previous))
            game.nominate(actor, target, plans[-1].text)

        post(1, 5)
        post(2, 7)
        post(6, 8)
        execute(game, 8)
        game.resolve_night(attack=4, divinations={4: 2})
        post(1, 5, 5)
        views.append(game.view(2))
        reason = vote_reasons(game.view().events)[0]
        game.challenge(2, reason, recall=True)
        plans.append(Plan(reason.actor, game.view().events[-1].text, reason=reason,
                          tactic=Tactic.BUS, previous=7))
        post(6, 5, 8)  # Seat 8 was executed and no longer counts for continuity.
        execute(game, 5)
        game.resolve_night(attack=3)
        execute(game, 7)
        with patch.object(audit, "propose_plan", side_effect=plans) as planner:
            result = audit.evaluate({"games": [_record(game, 0, "talk")]})
        self.assertEqual([c.args[0] for c in planner.call_args_list], views)
        stats = result["overall"]
        self.assertEqual((stats["continued"], stats["revised"]), (1, 1))
        self.assertEqual(stats["tactics_by_role"], {"wolf": 4, "madman": 2})
        self.assertEqual(stats["by_tactic"]["bus"]["count"], 1)
        self.assertEqual(stats["by_tactic"]["defend"]["executions"]["count"], 1)
        self.assertEqual(stats["tactic_executions"], {"count": 3, "total": 6, "rate": 0.5})
