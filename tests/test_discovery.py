"""Independent checks on the search, the public protocol and legal execution."""
from dataclasses import replace
from itertools import combinations, product
import json
import unittest
from unittest.mock import patch

from momokuri import Claim, Game, Role as R, decide, propose_claim
from momokuri._council import active, council
from momokuri.discovery import TOWN, opening_search, search
from momokuri.record import FORMAT, PHASE29, Record
from tests.test_game import A, F, execute, swap


def stand(fakes, *, omit=()):
    g = Game("F", roles=swap(F, 0, 8))
    g.resolve_night(divinations={4: 3})
    for i in sorted(g.alive - {0} - set(omit)):
        g.claim(i, Claim(dict(zip((1, 2, 9), fakes)).get(i, g.roles[i])))
    return g


class ProtocolSearch(unittest.TestCase):
    def test_search_discovers_singletons_before_any_claim(self):
        plans = opening_search()
        self.assertEqual(len({p.groups for p in plans}), 15)
        self.assertEqual(sum(len(p.responses) for p in plans), 109)
        self.assertEqual(plans[0].groups, tuple((r,) for r in TOWN))
        self.assertEqual((plans[0].worst_pairs, plans[0].guaranteed_clear), (21, 1))
        self.assertEqual((plans[1].worst_pairs, plans[-1].worst_pairs), (26, 36))
        self.assertEqual(len(plans[0].responses), 20)
        # No danger, no information advantage. The same tie-break favors silence.
        self.assertEqual(len(search(TOWN, 0, 0)[0].groups), 1)

    def test_two_wolves_without_a_helper_change_the_winner_and_disable_fo(self):
        # Same six town cards, one fewer adversarial declaration.
        alternatives = search((*TOWN, R.HUNTER, R.VILLAGER), 2, 0)
        best = alternatives[0]
        self.assertEqual(best.groups, ((R.SEER, R.MEDIUM), (R.HUNTER,), (R.VILLAGER,)))
        self.assertEqual((best.worst_pairs, best.guaranteed_clear), (9, 2))
        g = stand([R.HUNTER]*3, omit=(3,))
        with patch("momokuri._council.opening_search", return_value=alternatives):
            self.assertFalse(active(g.view()))
            self.assertIsNone(propose_claim(g.view(3)))

    def test_all_distributions_against_explicit_seat_assignments(self):
        # Independent oracle: choose two specific wolves and one specific
        # helper, then deduplicate the pairs over possible helper seats.
        for p in opening_search():
            for response in p.responses:
                labels = [g for g, n in enumerate(response.counts) for _ in range(n)]
                pairs, enemies = set(), set()
                for impostors in combinations(range(9), 3):
                    if tuple(sum(labels[i] == g for i in impostors)
                             for g in range(len(p.groups))) == response.excess:
                        enemies.update(impostors)
                        pairs.update(combinations(impostors, 2))
                self.assertEqual(len(pairs), response.pairs)
                self.assertEqual(9-len(enemies), response.cleared)

    def test_all_twenty_claim_shapes_reach_the_engine(self):
        seen = set()
        for fakes in product(TOWN, repeat=3):
            shape = tuple(fakes.count(role) for role in TOWN)
            if shape in seen:
                continue
            seen.add(shape)
            g = stand(fakes)
            plan = council(g.view())
            expected = next(r for r in opening_search()[0].responses if r.excess == shape)
            self.assertEqual(plan.pairs, expected.pairs)
            self.assertEqual(len(plan.cleared), expected.cleared)
            self.assertFalse(set(plan.cleared) & {1, 2, 9})
            self.assertNotIn(plan.target, plan.cleared)
            self.assertLessEqual(len(plan.testers), 1)
            for i, t in plan.guards:
                self.assertNotEqual(i, t)
                self.assertNotIn(plan.target, (i, t))
        self.assertEqual(len(seen), 20)


class Execution(unittest.TestCase):
    def test_public_trigger_excludes_other_variants_and_cursed_first_seat(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 3, 5: 1})
        self.assertFalse(active(g.view()))
        for cards, target in [(F, 3), (swap(F, 0, 8), 0)]:
            g = Game("F", roles=cards)
            self.assertFalse(active(g.view()))
            g.resolve_night(divinations={4: target})
            self.assertFalse(active(g.view()))

    def test_incomplete_retracted_or_impossible_claims_do_not_certify_anyone(self):
        g = stand([R.HUNTER]*3, omit=(3,))
        self.assertIsNone(council(g.view()))
        self.assertEqual(propose_claim(g.view(3)), Claim(R.VILLAGER))
        self.assertIsNone(propose_claim(g.view(0)))
        g.claim(3, Claim(R.VILLAGER))
        self.assertIsNotNone(council(g.view()))
        g.claim(4, Claim(R.SEER, retract=True))
        self.assertIsNone(council(g.view()))
        g.claim(4, Claim(R.VILLAGER))
        self.assertIsNone(council(g.view()))

    def test_real_claims_do_not_change_with_private_information(self):
        g = stand([R.SEER, R.VILLAGER, R.VILLAGER])
        plan = council(g.view())
        for i in g.alive:
            self.assertEqual(council(g.view(i)), plan)
        g.vote(3, 1)
        self.assertEqual(council(g.view(3)), plan)
        self.assertEqual(plan.guards, ((6, 7), (7, 6)))
        self.assertEqual(plan.testers, (1,))
        self.assertIsNone(decide(g.view(3), samples=1))
        self.assertEqual(decide(g.view(8), samples=1).target, plan.target)

    def test_three_hunters_give_redundant_protection(self):
        g = stand([R.HUNTER, R.VILLAGER, R.VILLAGER])
        plan = council(g.view())
        self.assertEqual(plan.cleared, (4, 5))
        self.assertGreaterEqual(sum(t == 4 for _, t in plan.guards), 2)
        execute(g, 1)  # A different actual execution removes one guard candidate.
        revised = council(g.view())
        self.assertNotIn(1, dict(revised.guards))
        for i in (6, 7):
            self.assertEqual(decide(g.view(i), samples=1).target, dict(revised.guards)[i])
        self.assertEqual(decide(g.view(4), samples=1).target, 0)

    def test_fox_test_survives_spy_exit_and_does_not_assume_player_compliance(self):
        g = stand([R.SEER, R.VILLAGER, R.VILLAGER])
        execute(g, 2)
        self.assertEqual(council(g.view()).testers, (1,))
        self.assertNotEqual(decide(g.view(4), samples=1).target, 0)
        g.resolve_night(attack=6, guards={6: 7, 7: 6}, divinations={4: 8}, depart=True)
        self.assertIn(4, council(g.view()).cleared)
        self.assertNotIn(4, council(replace(g.view(), participant=1)).cleared)
        self.assertEqual(g.view().events[-1].missing, (9,))

    def test_divination_can_confirm_seer_even_when_also_attacked(self):
        g = stand([R.VILLAGER, R.VILLAGER, R.SEER])
        execute(g, 2)
        self.assertEqual(council(g.view()).testers, (4,))
        g.resolve_night(attack=4, guards={6: 7, 7: 6}, divinations={4: 0})
        self.assertEqual(set(g.view().events[-1].missing), {0, 4})
        self.assertFalse(council(g.view()).seers)

    def test_human_villager_can_wait_before_joining(self):
        match = Record(variant="F", seed=7203, human=4, samples=4)
        for _ in range(10):  # First night, invitation, eight AI claims.
            match.act({"type": "step"})
        state = match.session.state()
        self.assertIsNone(state["review"])
        self.assertIsNone(state["claims"][4])
        self.assertEqual(sum(bool(c) for c in state["claims"]), 8)
        self.assertIsNone(council(match.session.game.view()))
        match.act({"type": "claim", "role": "villager"})
        match.act({"type": "step"})
        self.assertIn("護衛案", match.session.state()["events"][-1]["text"])

    def test_versions_keep_their_original_openings(self):
        for version in (FORMAT, PHASE29, FORMAT):
            r = Record(variant="F", seed=7203, human=None, samples=1, version=version)
            for _ in range(2):
                r.act({"type": "step"})
            latest = r.session.state()["events"][-1]
            self.assertEqual("全員CO" in latest["text"], version == FORMAT)
            saved = json.loads(json.dumps(r.export()))
            self.assertEqual(Record.restore(saved).export(), saved)
