"""Public policy certificates, legal replies, journals and cross-variant research."""
from dataclasses import replace
from random import Random
import unittest

from examples.phase38 import cases, replay
from momokuri import Claim, Game, Role as R, Rules, decide
from momokuri._council import council, _worlds
from momokuri.discovery import fo_worlds, opening_search
from momokuri.night import resolve
from momokuri.record import FORMAT, PHASE34, Record
from momokuri.reports import hypotheses, report
from momokuri.research import Order, majority, replies, study
from momokuri.version import research
from tests.test_evolution import endings
from tests.test_game import A, B, C, F, execute


def position():
    response = next(r for r in opening_search()[0].responses if r.counts == (1, 4, 2, 2))
    w = next(w for w in fo_worlds(response) if w[2] is R.WOLF)
    game = Game("F", roles=w)
    game.resolve_night(divinations={1: 2})
    game.claim(1, Claim(R.SEER, 1, 2, True))
    for i in range(2, 10):
        game.claim(i, Claim(R.MEDIUM if i < 6 else w[i]))
    return game


class PublicPolicy(unittest.TestCase):
    def test_shapes_are_complete_with_both_helpers(self):
        count = 0
        for r in opening_search()[0].responses:
            ws = tuple(fo_worlds(r))
            self.assertEqual(len(ws), len(set(ws)))
            self.assertEqual(len(ws), 2*sum(R.SPY in w for w in ws))
            self.assertEqual(r.pairs, len({tuple(i for i, role in enumerate(w) if role is R.WOLF)
                                           for w in ws}))
            count += len(ws)
        self.assertEqual(count, 1320)
        self.assertEqual(len(list(cases(3))), 56)

    def test_fox_first_then_known_black_beats_every_attack(self):
        g = position()
        worlds = _worlds(g.view())
        result = study("F", worlds, g.alive, depth=3, beam=2)
        self.assertTrue(result.proven)
        self.assertEqual(result.total, 12)
        self.assertEqual(result.order, Order(0, ((6, 1), (7, 1)), ((1, 3),)))
        self.assertEqual({c.order.vote for _, c in result.branches}, {2})
        self.assertEqual(replay(worlds, result, g.alive)[-1], 1014)
        with self.assertRaises(ValueError):
            replay(worlds, replace(result, branches=result.branches[1:]), g.alive)
        self.assertFalse(study("F", worlds, g.alive, depth=3, budget=1).proven)

    def test_proof_reaches_actual_ballot_and_orders_without_hidden_state(self):
        g = position()
        token = research.set(True)
        self.addCleanup(research.reset, token)
        plan = council(g.view())
        self.assertEqual(plan.depth, 3)
        for i in range(10):
            self.assertEqual(council(g.view(i)), plan)
        self.assertEqual(decide(g.view(1), samples=1).target, 0)
        execute(g, 0)
        for i, t in (*plan.guards, *plan.inspections):
            self.assertEqual(decide(g.view(i), samples=1).target, t)
        g.resolve_night(attack=6, divinations={1: 3}, guards=dict(plan.guards))
        g.claim(1, Claim(R.SEER, 2, 3, False))
        self.assertIn(g.roles, _worlds(g.view()))
        self.assertEqual(council(g.view()).target, 2)

    def test_unseen_reading_does_not_split_information_set(self):
        worlds, live = endings()
        order = Order(5, ((3, 8), (6, 8)), ((1, 3),))
        for trusted, attack in (({1}, 1), (set(), 8)):
            groups = {obs for w in worlds for action, obs in
                      replies(w, live-{5}, 2, order, trusted, Rules()) if action[0] == attack}
            self.assertEqual(len(groups), 1)
            self.assertFalse(next(iter(groups)).readings)

    def test_proof_requires_village_votes_even_for_a_known_wolf(self):
        worlds, live = endings()
        self.assertTrue(study("F", worlds, live, beam=12).proven)
        self.assertFalse(study("F", worlds[:1], {5, 6, 8}, depth=1).proven)
        self.assertFalse(majority(A, {1, 3, 9}, 1))
        self.assertFalse(majority(B, {1, 3, 9}, 1))
        with self.assertRaises(ValueError):
            study("F", worlds, {1, 6})

    def test_versions_are_isolated(self):
        for version in (FORMAT, PHASE34, FORMAT):
            match = Record(variant="F", seed=7203, human=None, version=version)
            self.assertEqual(match._run(research.get), version == FORMAT)
            for _ in range(4):
                match.act({"type": "step"})
            self.assertIsNone(match.session.state()["review"])
            data = match.export()
            self.assertEqual(Record.restore(data).export(), data)
            self.assertFalse(research.get())


class OtherVariants(unittest.TestCase):
    def test_replies_match_every_legal_engine_order(self):
        # Include simultaneous fox curse and kill, noble substitution, execution
        # of the revival target, both spy orderings and a dead ability user.
        for w, order in ((A, Order(3, ((6, 4),), ((4, 0), (5, 1)))),
                         (B, Order(3, (), ((4, 1),))),
                         (C, Order(3, ((6, 4),), ((4, 8),), 3)),
                         (F, Order(3, ((6, 7), (7, 6)), ((4, 8),)))):
            dusk = frozenset(range(10)) - {order.vote}
            for first in (True, False):
                rules = Rules(departure_before_attack=first)
                actual = {a: obs.alive for a, obs in replies(w, dusk, 3, order, dusk, rules)}
                expected = {}
                for attack in dusk-{1, 2}:
                    for depart in ([False, True] if R.SPY in w else [False]):
                        for rate in (0, 1):
                            r = resolve(w, dusk, 3, replace(rules, revival_rate=rate), Random(1),
                                        attack=attack, divinations=dict(order.scans),
                                        guards=dict(order.guards), revive=order.revive, depart=depart)
                            live = dusk.difference(dict(r.deaths)) - {r.departed}
                            if r.revived is not None:
                                live |= {r.revived}
                            expected[attack, depart, r.revived] = live
                self.assertEqual(actual, expected)
                if w == B:
                    self.assertEqual(actual[0, False, None], dusk-{9})

    def test_forced_revival_and_zero_or_certain_rate(self):
        live = frozenset(range(1, 10))
        order = Order(3, ((6, 4),), ((4, 1),), 0)
        for p, expected in ((0, {None}), (0.6, {0, None}), (1, {0})):
            rules = Rules(first_revival_rate=p, allow_skip_revival=False)
            self.assertEqual({a[2] for a, _ in replies(C, live-{3}, 3, order, live, rules)}, expected)
            result = study("C", (C,), live, day=3, rules=rules)
            self.assertIsNotNone(result.order.revive)

    def test_generic_report_marks_sampling_and_rejects_private_views(self):
        for variant in "ABC":
            game = Game(variant, seed=42)
            with self.assertRaises(ValueError):
                hypotheses(game.view(1))
            game.resolve_night(divinations={i: 1 for i, role in enumerate(game.roles) if role is R.SEER})
            result = report(game.view(), [])
            self.assertIn("等間隔", result["markdown"])
            self.assertIn("戦術研究", result["markdown"])
            self.assertEqual(result["rows"][0]["total"], 16)
            self.assertIn("followup", result["rows"][0])
