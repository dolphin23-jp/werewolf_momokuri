"""The opponent model can change advice, never the set of feasible deals."""
from dataclasses import replace
import json
import unittest

from momokuri import Role as R
from momokuri.adaptation import (Trends, WINDOW, distribution, observe, scan_order,
                                  summarize, trends, validate, weighted)
from momokuri._counterplay import counter_cover, cover_scores
from momokuri._council import _worlds, council, public_view
from momokuri._policy import BASE
from momokuri.record import FORMAT, PHASE33, Record, _checksum
from tests.test_discovery import stand
from tests.test_evolution import endings

ROW = ("hunter", "villager", "medium", "villager", "village")


def game():
    return stand([R.MEDIUM, R.HUNTER, R.VILLAGER])


class Learning(unittest.TestCase):
    def test_observations_require_a_completed_fo_and_ignore_unpublished_results(self):
        state = dict(variant="F", roles=["fox", "wolf", "wolf", "seer", "medium",
                     "hunter", "hunter", "villager", "villager", "spy"], outcome=None)
        events = [dict(type="dawn", day=2, missing=[])]
        for i, role in enumerate(("hunter", "villager", "seer", "medium",
                                  "hunter", "hunter", "villager", "villager", "medium"), 1):
            events.append(dict(type="speech", actor=i, claim=dict(role=role, night=None)))
        events.append(dict(type="ballot", day=2, round=1,
                           votes=[[i, 4 if i != 4 else 5] for i in range(10)]))
        state.update(events=events, review={"reports":[{"divinations":[[3, 8]]}]})
        self.assertIsNone(observe(state))
        state["outcome"] = dict(side="village")
        self.assertEqual(observe(state), (*ROW[:3], None, "village"))
        events.append(dict(type="speech", actor=3, claim=dict(role="seer", target=8, night=3)))
        self.assertEqual(observe(state), ROW)
        events[0]["missing"] = [0]
        self.assertIsNone(observe(state))
        events[0]["missing"] = []
        del events[1]
        self.assertIsNone(observe(state))

    def test_profile_changes_vote_without_eliminating_any_world(self):
        g = game()
        neutral = council(g.view())
        public = public_view(g.view())
        worlds = _worlds(public)
        model = Trends((ROW,)*WINDOW)
        token = trends.set(model)
        try:
            adapted = council(g.view())
            self.assertNotEqual(neutral.target, adapted.target)
            self.assertEqual((neutral.cleared, neutral.pairs), (adapted.cleared, adapted.pairs))
            self.assertEqual(worlds, _worlds(public))
            self.assertGreaterEqual(min(weighted(worlds, public.events, model)), 1)
            for seat in g.alive:
                self.assertEqual(council(g.view(seat)), adapted)
        finally:
            trends.reset(token)
        self.assertEqual(council(g.view()), neutral)

    def test_pack_responds_to_votes_readings_and_losses(self):
        ranks = cover_scores(BASE.pack)
        def odds(vote, scan, won):
            row = ("hunter", "villager", vote, scan, "wolves" if won else "village")
            model = Trends((row,)*WINDOW)
            values = dict(distribution(ranks, model))
            self.assertEqual(len(values), 10)
            self.assertGreater(min(values.values()), 0)
            return values["hunter", "villager"]/sum(values.values())
        base = odds("medium", None, True)
        self.assertLess(odds("villager", None, True), base)
        self.assertLess(odds("medium", "hunter", True), base)
        self.assertLess(odds("medium", None, False), base)

    def test_shared_choice_respects_human_and_does_not_read_helper(self):
        g = game()
        token = trends.set(Trends((ROW,)))
        try:
            pairs = set()
            for seed in range(40):
                pair = tuple(counter_cover(g.view(i), seed) for i in (1, 2))
                self.assertEqual(counter_cover(replace(g.view(1), private=()), seed), pair[0])
                pairs.add(tuple(sorted(pair)))
            self.assertGreater(len(pairs), 1)
            self.assertIsNone(counter_cover(replace(g.view(1), participant=2), 1))
            self.assertIsNone(counter_cover(g.view(9), 1))
        finally:
            trends.reset(token)

    def test_scans_require_confirmed_living_seer_and_no_fox(self):
        worlds, seats = endings()
        self.assertEqual(scan_order(worlds, (4, 1), seats), (1, 3))
        for invalid in (seats-{1}, seats|{0}):
            self.assertIsNone(scan_order(worlds, (4, 1), invalid))
        self.assertIsNone(scan_order(worlds[:1], (1,), seats))

    def test_anonymous_summary_and_memory_validation(self):
        rows = [list(ROW)]*WINDOW
        self.assertEqual(summarize(validate(rows))[0], {ROW[:2]: WINDOW})
        for bad in (False, rows+[list(ROW)], [[]], [["wolf", *ROW[1:]]],
                    [[ROW[1], ROW[0], *ROW[2:]]], [[*ROW[:4], "??"]]):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_replay_keeps_frozen_history_without_cross_session_leakage(self):
        entries = [list(ROW)]
        match = Record(variant="F", seed=7203, samples=1, human=None, history=entries)
        earlier = Record(variant="F", seed=7203, samples=1, human=None, version=PHASE33)
        entries.clear()
        for _ in range(12):
            for r in (match, earlier):
                r.act({"type":"step"})
                self.assertIsNone(r.session.state()["review"])
                self.assertIsNone(trends.get())
        self.assertNotIn("history", earlier.export()["setup"])
        self.assertEqual(match.export()["format"], FORMAT)
        self.assertEqual(match.export()["setup"]["history"], [list(ROW)])
        for r in (match, earlier):
            saved = json.loads(json.dumps(r.export()))
            self.assertEqual(Record.restore(saved).export(), saved)
        bad = match.export()
        bad["setup"]["history"][0][0] = "wolf"
        del bad["checksum"]
        bad["checksum"] = _checksum(bad)
        with self.assertRaises(ValueError):
            Record.restore(bad)
        self.assertEqual(match.export()["setup"]["history"], [list(ROW)])
        with self.assertRaises(ValueError):
            Record(variant="A", seed=31, human=None, history=[])
