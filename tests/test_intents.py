"""A listener must reconstruct the case from observations, not the real tactic."""

from dataclasses import FrozenInstanceError, replace
import json
import unittest

from examples.benchmark import _record
from examples.evaluate_intents import evaluate
from examples.evaluate_votes import _snapshots
from examples.intents import position
from examples.strategy import decision_log
from momokuri import (
    Claim, Game, IntentKind as Kind, Role as R, Speech, decide, describe_intent,
    infer, propose_plan,
)
from tests.test_game import A, B, execute, swap


def morning(roles=swap(B, 0, 3)):
    game = Game("B", seed=0, roles=roles)
    game.resolve_night(divinations={4: 2})
    return game


def defend(game):
    game.claim(4, Claim(R.SEER, 1, 2, True))
    game.nominate(1, 4, "席4を疑うよ。")


def next_day(game, vote=4):
    for i in sorted(game.alive):
        game.vote(i, vote if i == 1 else 4 if i == 8 else 8)
    game.resolve_night(attack=9, divinations={4: 3})


class IntentTests(unittest.TestCase):
    def test_private_soft_pair_and_real_vote_priority(self):
        game = morning()
        defend(game)
        view = game.view(3)
        before, after = infer(view, use_intents=False), infer(view)
        read, = after.intents
        self.assertEqual((read.kind, read.actor, read.target, read.focus), (Kind.DEFEND, 1, 4, 2))
        self.assertEqual(read.citation, (2, 2))
        with self.assertRaises(FrozenInstanceError):
            read.points = 9
        self.assertEqual((before._possible, before.deductions), (after._possible, after.deductions))
        pair = {1: R.WOLF, 2: R.WOLF}
        self.assertGreater(after.probability(pair), before.probability(pair))
        self.assertGreater(after.hostility(1), before.hostility(1))
        self.assertTrue(after.allows({1: R.VILLAGER, 4: R.WOLF}))
        self.assertFalse(infer(view, use_claims=False).intents)
        self.assertFalse(infer(view, use_votes=False).intents)
        self.assertFalse(infer(game.view(1)).intents)
        decision = decide(view, samples=1)
        self.assertEqual(decision.intents, after.intents)
        self.assertTrue(any("擁護の可能性" in line for line in decision_log(view, decision)))
        priority = next(o.priority for o in decision.ranking if o.target == 1)
        self.assertAlmostEqual(priority, after.probability({1: R.WOLF}))
        self.assertIn("席2をかばった", describe_intent(read))

    def test_identical_public_facts_hide_role_words_and_pending_ballots(self):
        games = [morning(), morning(swap(swap(B, 0, 3), 1, 7))]
        for g in games:
            defend(g)
        self.assertNotEqual(games[0].roles, games[1].roles)
        self.assertEqual(infer(games[0].view(3)), infer(games[1].view(3)))
        game = games[0]
        expected = infer(game.view(3))
        game.vote(1, 2)
        game.speak(8, "これは身内切り！ 席1は狼だ！")
        game.nominate(1, 4, "私は狂人。")
        self.assertEqual(infer(game.view(3)), expected)
        view = game.view(3)
        redacted = replace(view, events=tuple(replace(e, text="…") if isinstance(e, Speech)
                                               else e for e in view.events))
        self.assertEqual(infer(redacted), expected)

    def test_innocent_replies_and_unrelated_chain_are_not_alliances(self):
        for actor, target in ((2, 4), (4, 2)):
            g = morning()
            g.claim(4, Claim(R.SEER, 1, 2, True))
            g.nominate(actor, target, "吊ろう。")
            self.assertFalse(infer(g.view(3)).intents)
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 2, 5: 1})
        g.claim(4, Claim(R.SEER, 1, 2, False))
        g.nominate(3, 2, "席2。")
        g.nominate(2, 3, "席3。")
        g.nominate(4, 3, "私の白を疑うの？")
        self.assertFalse(infer(g.view(8)).intents)
        g = morning()
        g.nominate(4, 2, "席2。")
        g.nominate(1, 4, "席4。")
        self.assertFalse(infer(g.view(3)).intents)

    def test_only_an_active_report_can_support_a_redirect(self):
        g = morning()
        g.claim(4, Claim(R.SEER, 1, 2, True))
        g.nominate(7, 2, "判定を信じる。", trust=4)
        g.nominate(1, 7, "席7に投票。")
        read, = infer(g.view(3)).intents
        self.assertEqual((read.kind, read.actor, read.focus), (Kind.STEER, 1, 2))
        self.assertIn("誘導", describe_intent(read))
        self.assertFalse(infer(g.view(4)).intents)  # No reinforcement from one's own story.
        g.claim(4, Claim(R.SEER, retract=True))
        self.assertFalse(infer(g.view(3)).intents)
        g.claim(4, Claim(R.SEER, 1, 2, True))
        self.assertFalse(infer(g.view(3)).intents)

    def test_single_critic_repeats_do_not_stack_different_critics_can_matter(self):
        g = morning()
        g.nominate(3, 2, "席2。")
        g.nominate(1, 3, "席3。")
        next_day(g, 3)
        g.nominate(4, 2, "席2。")
        g.nominate(1, 4, "席4。")
        read, = infer(g.view(5)).intents
        self.assertEqual((read.kind, read.earlier.critic, read.link.critic), (Kind.DEFEND, 3, 4))
        self.assertIn("2日目も3日目も", describe_intent(read))
        g.nominate(1, 7, "考え直した。")
        self.assertFalse(infer(g.view(5)).intents)

    def test_own_bluff_and_questions_cannot_manufacture_suspicion(self):
        g = morning()
        g.claim(7, Claim(R.SEER, 1, 2, True))
        g.nominate(4, 2, "席2。", trust=7)
        g.nominate(1, 4, "席4。")
        self.assertFalse(infer(g.view(7)).intents)
        g = morning()
        g.nominate(3, 4, "席4。")
        g.nominate(4, 3, "その提案を疑う。", cites=(2, 1))
        g.nominate(1, 4, "席4。")
        self.assertFalse(infer(g.view(7)).intents)

    def test_only_preexisting_distinct_pressure_matters(self):
        for earlier, veto in ((False, False), (True, True)):
            g = morning()
            defend(g)
            next_day(g, 2 if veto else 4)
            for _ in range(2):
                g.nominate(4, 2, "席2。")  # Same speaker as the seer.
            if earlier:
                g.nominate(7, 2, "席2。")
            g.nominate(1, 2, "席2。")
            if not earlier:
                g.nominate(7, 2, "席2。")  # Too late.
                g.nominate(1, 2, "席2。")
            self.assertNotIn(Kind.BUS, [r.kind for r in infer(g.view(3)).intents])

    def test_bus_shifts_same_pair_even_after_execution_without_proving_it(self):
        g = position()
        self.assertFalse(infer(g.view(7)).intents)  # Own suggestion cannot supply the second voice.
        for voted in (False, True):
            if voted:
                execute(g, 2)
            view = g.view(3)
            basic, heard = infer(view, use_intents=False), infer(view)
            read, = heard.intents
            self.assertEqual((read.kind, read.actor, read.focus), (Kind.BUS, 1, 2))
            self.assertEqual(heard._possible, basic._possible)
            pair = {1: R.WOLF, 2: R.WOLF}
            p, q = basic.probability(pair), heard.probability(pair)
            self.assertAlmostEqual(q / (1 - q), 2 * p / (1 - p))

    def test_proposal_cites_only_public_facts_and_replays(self):
        g = position()
        plan = propose_plan(g.view(3))
        self.assertEqual((plan.target, plan.cites, plan.read.kind), (1, (3, 3), Kind.BUS))
        self.assertIsNone(plan.tactic)
        self.assertIn("身内切り", plan.text)
        self.assertNotIn("%", plan.text)
        previous = g.view()
        for bad in ((3, 2), (3, 4), (2, 1), (3, True), (0, 0), (3,), 1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                g.nominate(3, plan.target, plan.text, cites=bad)
            self.assertEqual(g.view(), previous)
        g.nominate(3, plan.target, plan.text, cites=plan.cites)
        public = g.view()
        self.assertEqual(public.events[-1].cites, (3, 3))
        for attribute in ("read", "points", "intents", "tactic", "focus"):
            self.assertFalse(hasattr(public.events[-1], attribute))
        other = propose_plan(g.view(5))
        self.assertFalse(other and other.cites)
        execute(g, 2)
        g.resolve_night(attack=7, divinations={4: 1})
        execute(g, 1)
        self.assertFalse(infer(g.view(3)).intents)
        row = json.loads(json.dumps(_record(g, 0, "talk")))
        self.assertEqual(list(_snapshots(row))[0], public)
        result = evaluate({"games": [row]})
        self.assertEqual(result["overall"]["by_kind"]["bus"]["matched"], 1)
        self.assertEqual(result["proposals"][-1]["read"], "bus")
        del row["nominations"][-1]["cites"]
        with self.assertRaisesRegex(ValueError, "席3"):
            evaluate({"games": [row]})
