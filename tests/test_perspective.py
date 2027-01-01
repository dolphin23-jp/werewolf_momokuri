"""Public observer estimates and private tactical tie-breakers."""

import json
import unittest
from dataclasses import asdict

from momokuri import Claim, Evidence, Game, Role, Tactic, decide
from momokuri.perspective import perspective
from tests.test_game import B, C, F, execute, swap


def debate(variant="B"):
    game = Game(variant, roles={"B": swap(B, 0, 3), "F": F, "C": C}[variant], seed=0)
    game.resolve_night(divinations={4: 1})
    game.claim(4, Claim(Role.SEER, 1, 1, True))
    game.nominate(3, 1, "席1が怪しい。", trust=4)
    game.nominate(5, 1, "私も席1。", trust=4)
    game.nominate(8, 7, "私は席7。")
    game.nominate(2, 7, "席7に入れたい。")
    return game


class PerspectiveTests(unittest.TestCase):
    def test_private_roles_whispers_orders_and_sealed_votes_cannot_shift_the_table(self):
        boards = []
        for play, roles, target in ((Tactic.FEUD, F, 1), (None, swap(F, 1, 7), 6)):
            game = Game("F", roles=roles)
            game.whisper(2, "明日のこと", play=play)
            game.resolve_night(divinations={4: target})
            game.nominate(3, 1, "気になる。")
            game.open_voting()
            board = perspective(game.view())
            game.vote(3, target)
            for seat in (2, 3, 4, 9):
                self.assertEqual(perspective(game.view(seat)), board)
            boards.append(board)
        self.assertEqual(*boards)

    def test_distinct_listener_estimates_and_one_vote_per_voter(self):
        g = debate()
        board = perspective(g.view())
        self.assertLess(board.observer(1).trust[4], board.trust[4])
        self.assertGreater(board.observer(3).trust[4], board.trust[4])
        self.assertGreater(board.observer(3).suspicion[1], board.observer(7).suspicion[1])
        self.assertAlmostEqual(sum(board.pressure), len(g.alive))
        for row in board.observers:
            self.assertEqual(row.votes[row.seat], 0)
            self.assertEqual(row.votes[0], 0)
            self.assertAlmostEqual(sum(row.votes), 1)
        g.nominate(3, 1, "やっぱり席1。", trust=4)
        self.assertEqual(perspective(g.view()), board)
        g.claim(4, Claim(Role.SEER, retract=True))
        self.assertIsNone(perspective(g.view()).observer(3).trust[4])

    def test_runoff_uses_opened_ballot_and_ended_game_is_not_a_snapshot(self):
        game = debate()
        for i in sorted(game.alive):
            game.vote(i, i % 9 + 1)
        row = perspective(game.view()).observer(3)
        self.assertGreater(row.votes[4], row.votes[1])
        execute(game, 1)
        game.resolve_night(attack=7, divinations={4: 3})
        execute(game, 2)
        with self.assertRaises(ValueError):
            perspective(game.view(3))

    def test_pack_and_helpers_can_coordinate_on_a_viable_alternative(self):
        for variant, helper in (("B", 6), ("F", 9)):
            game = debate(variant)
            for seat in (1, helper):
                decision = decide(game.view(seat), samples=2)
                alternatives = {a.target for a in decision.adjustments if a.code == "countervote"}
                self.assertIn(7, alternatives)
                self.assertNotIn(1, alternatives)
                self.assertNotIn(2, alternatives)
                json.dumps([decision.perspective.summary(seat),
                            [asdict(a) for a in decision.adjustments]])

    def test_wolf_attack_accounts_for_hostile_voters_and_possible_protection(self):
        for variant in ("B", "F"):
            game = debate(variant)
            execute(game, 7)
            choice = decide(game.view(1), samples=2)
            notes = {(a.target, a.code): a.delta for a in choice.adjustments}
            self.assertGreater(notes[3, "threat"], 0)
            if variant == "F":
                self.assertLess(notes[4, "hunt"], 0)
                self.assertTrue(any("護衛" in a.reason for a in choice.adjustments
                                    if a.target == 4 and a.code == "hunt"))
            else:
                self.assertGreater(notes[4, "hunt"], 0)
                self.assertNotIn((4, "guard"), notes)

    def test_fox_can_remove_a_seer_or_finish_by_eliminating_the_last_wolf(self):
        game = debate("C")
        choice = decide(game.view(8), samples=2)
        self.assertIn((4, "seer"), {(a.target, a.code) for a in choice.adjustments})
        execute(game, 1)
        game.resolve_night(attack=7, divinations={4: 2}, guards={6: 4})
        hypothesis = Evidence("remaining wolf", {1: Role.WOLF, 2: Role.WOLF}, 30)
        choice = decide(game.view(8), samples=2, evidence=[hypothesis])
        bonus = {a.target: a.delta for a in choice.adjustments if a.code == "fox_finish"}
        self.assertGreater(bonus[2], 1)
        self.assertEqual(choice.perspective, perspective(game.view()))
