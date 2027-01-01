"""Regression cases for the public solver, wolf counterplay and coevolution."""
from dataclasses import asdict, replace
from itertools import product
import json
from random import Random
import unittest

from examples.phase33 import promote
from momokuri import Game, Role as R, Rules, decide, propose_claim
from momokuri._council import council
from momokuri._counterplay import counter_cover, cover_scores, raid
from momokuri._finish import finish, losses, observations
from momokuri._policy import BASE, CHAMPION, Pack, Policy, Village, policy
from momokuri.discovery import TOWN
from momokuri.evolution import match, scenarios, tournament, train
from momokuri.night import resolve
from momokuri.outcome import Side
from momokuri.record import FORMAT, PHASE30, Record
from tests.test_discovery import stand
from tests.test_game import F, execute, swap


def endings():
    # F10207. The last wolf and the surviving hunter both claim hunter.
    first = (R.FOX, R.SEER, R.WOLF, R.HUNTER, R.MEDIUM, R.MADMAN, R.WOLF,
             R.HUNTER, R.VILLAGER, R.VILLAGER)
    return (first, swap(first, 3, 6)), frozenset((1, 3, 5, 6, 8))


class Endgame(unittest.TestCase):
    def test_remove_helper_then_let_the_surviving_seer_split_hunters(self):
        worlds, live = endings()
        self.assertIsNone(finish(worlds, live, depth=1))
        line = finish(worlds, live)
        self.assertEqual((line.target, line.ballots), (5, 2))
        self.assertEqual(line.guards, ((3, 1), (6, 1)))
        self.assertEqual(line.scan, (1, 3))
        groups = observations(worlds, live - {5}, line.guards, line.scan)
        self.assertEqual(len(groups), line.branches)
        for (seats, result), ws in groups.items():
            self.assertIn(1, seats)
            self.assertIsNotNone(result)
            nxt = finish(tuple(ws), seats, depth=1)
            self.assertTrue(all(w[nxt.target] is R.WOLF for w in ws))

    def test_seer_killed_cannot_disambiguate_the_next_vote(self):
        worlds, live = endings()
        seats = live - {5}
        groups = observations(worlds, seats, (), (1, 3))
        self.assertEqual(groups[seats-{1}, None], set(worlds))
        self.assertIsNone(finish(worlds, seats-{1}))

    def test_no_false_win_on_pp_fox_or_limit(self):
        worlds, live = endings()
        self.assertIsNone(finish(worlds, live, budget=1))
        self.assertIsNone(finish(worlds, live | {0}))
        self.assertIsNone(finish(worlds[:1], frozenset((5, 6, 8))))
        self.assertIsNone(finish(worlds, live - {8}))

    def test_public_losses_equal_night_engine_with_spy_and_protection(self):
        roles = swap(F, 0, 8)
        live = frozenset(range(1, 10))
        for targets in ((7, 9), (4, 4), (7, 6)):
            guards = dict(zip((6, 7), targets))
            expected = set()
            for attack, depart, first in product(sorted(live-{1, 2}), (True, False), (True, False)):
                report = resolve(roles, live, 2, Rules(departure_before_attack=first), Random(1),
                                 attack=attack, divinations={4: 1}, guards=guards,
                                 revive=None, depart=depart)
                gone = set(dict(report.deaths))
                if report.departed is not None:
                    gone.add(report.departed)
                expected.add(frozenset(gone))
            self.assertEqual(set(losses(roles, live, guards.items())), expected)


class Counterplay(unittest.TestCase):
    def test_simultaneous_cover_selection_excludes_human_packmate(self):
        g = Game("F", roles=swap(F, 0, 8))
        g.resolve_night(divinations={4: 1})
        ranks = cover_scores(CHAMPION.pack)
        self.assertEqual({p for _, _, p in ranks}, set(product(TOWN, repeat=2)))
        pair = tuple(counter_cover(g.view(i), 13) for i in (1, 2))
        self.assertIn(pair, [p for a, b, p in ranks if (a, b) == ranks[0][:2]])
        self.assertEqual(tuple(propose_claim(g.view(i), seed=13).role for i in (1, 2)), pair)
        self.assertIsNone(counter_cover(replace(g.view(1), participant=2), 13))
        self.assertIsNone(counter_cover(g.view(9), 13))
        self.assertNotEqual(cover_scores(Pack(1, 10))[0][2], ranks[0][2])

    def test_attack_uses_public_guard_directive_without_reading_orders(self):
        g = stand([R.VILLAGER, R.VILLAGER, R.VILLAGER])
        execute(g, 3)
        expected = raid(g.view(1))
        self.assertEqual(expected, raid(g.view(2)))
        victim, covered, total, count = expected
        self.assertGreater(total, 0)
        self.assertEqual(covered, 0)
        self.assertEqual(count, len(g.alive - {0, 1, 2}))
        self.assertNotIn(victim, {0, 1, 2})
        self.assertEqual(decide(g.view(1), samples=1).target, victim)
        self.assertIsNone(raid(g.view(9)))
        self.assertIsNone(raid(replace(g.view(1), participant=2)))

    def test_cache_and_versions_do_not_mix(self):
        g = stand([R.HUNTER, R.VILLAGER, R.MEDIUM])
        current = council(g.view())
        for version in (PHASE30, FORMAT, PHASE30):
            r = Record(variant="F", seed=10207, human=None, samples=1, version=version)
            for _ in range(6):
                r.act({"type": "step"})
            self.assertIsNone(r.session.state()["review"])
            self.assertEqual(r._run(policy.get), CHAMPION if version == FORMAT else None)
            data = json.loads(json.dumps(r.export()))
            self.assertEqual(Record.restore(data).export(), data)
            self.assertEqual(policy.get(), CHAMPION)
            self.assertEqual(council(g.view()), current)


class Evolution(unittest.TestCase):
    def test_full_match_gate_requires_improvement_against_a_fixed_opponent(self):
        challenger = Policy(Village(1, 3, 4, 5))
        win = dict(candidate="village", new="wolves")
        loss = dict(candidate="wolves", new="village")
        self.assertIs(promote([win], BASE, challenger), challenger)
        self.assertIs(promote([loss], BASE, challenger), BASE)
        self.assertIs(promote([win, loss], BASE, challenger), BASE)
        new_pack = Policy(pack=Pack(5, 1))
        self.assertIs(promote([loss], BASE, new_pack), new_pack)
        with self.assertRaises(ValueError):
            promote([win], BASE, Policy(challenger.village, new_pack.pack))
        with self.assertRaises(ValueError):
            promote([], BASE, challenger)

    def test_both_populations_change_in_response_to_results(self):
        v, p = Village(1, 2, 3, 4), Pack(1, 10)
        # Scores for each pairing, one board. The second candidate wins each
        # tie-break by aggregate score against the same opponents.
        def fixture(fn, tasks):
            self.assertEqual(len(tasks), 4)
            return [Side.DRAW, Side.WOLVES, Side.VILLAGE, Side.DRAW]
        winner, report = tournament([BASE.village, v], [BASE.pack, p], [33], fixture)
        self.assertEqual(winner, Policy(v, p))
        self.assertEqual(report["games"], 4)

    def test_reproducible_training_disjoint_validation_and_context_cleanup(self):
        kwargs = dict(seed=33001, generations=2, deals=1, size=2)
        a = train(**kwargs)
        self.assertEqual(a, train(**kwargs))
        seeds = {s for h in a["history"] for s in h["seeds"]}
        self.assertTrue(seeds.isdisjoint(a["validation"]["seeds"]))
        self.assertEqual(a["champion"], a["history"][-1]["selected"])
        self.assertEqual(a["initial"], asdict(BASE))
        with self.assertRaises(ValueError):
            match(scenarios(33001, 1)[0], Policy(pack=None))
        self.assertEqual(policy.get(), CHAMPION)
