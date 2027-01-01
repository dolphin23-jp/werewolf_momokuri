"""Exercise the real runner, including the boundary between talk and hidden votes."""

import unittest
from collections import Counter

from examples import benchmark, strategy
from momokuri import (
    Action, Claim, Game, Howl, Move, Phase, Role, Speech, Whisper, propose_nomination,
)
from momokuri._forecast import Signals
from momokuri.autoplay import play
from tests.test_game import A, C, execute


class DiscussionTests(unittest.TestCase):
    def test_counterargument_is_visible_but_does_not_cast_a_vote(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 3})
        g.claim(4, Claim(Role.SEER, 1, 3, False))
        g.claim(9, Claim(Role.SEER, 1, 3, True))
        for seat in (3, 4):
            proposal = propose_nomination(g.view(seat))
            self.assertEqual(proposal[0], 9)
            g.nominate(seat, *proposal)
            self.assertIsNone(g.view(seat).own_vote)
            self.assertIsNone(propose_nomination(g.view(seat)))
        public = Signals.from_view(g.view())
        self.assertEqual(public, Signals.from_view(g.view(4)))
        self.assertEqual(public.powers, {4, 9})
        self.assertEqual(public.accused, {3})
        self.assertEqual(public.nominations[4], 9)
        g.claim(9, Claim(Role.SEER, retract=True))
        self.assertFalse(Signals.from_view(g.view()).accused)
        execute(g, 9)
        g.resolve_night(attack=5, guards={6: 3}, divinations={4: 2})
        self.assertEqual(Signals.from_view(g.view()).nominations, (None,) * 10)
        self.assertIsNone(propose_nomination(g.view(4)))

    def test_living_first_seat_can_be_identified_from_the_public_dawn(self):
        g = Game("A", roles=A)
        g.resolve_night(divinations={4: 3, 5: 8})
        self.assertEqual(propose_nomination(g.view(3))[0], 0)
        self.assertIsNone(propose_nomination(g.view(0)))
        g.open_voting()
        self.assertIsNone(propose_nomination(g.view(3)))
        with self.assertRaises(ValueError):
            propose_nomination(g.view())


class AutoplayTests(unittest.TestCase):
    def test_all_variants_only_share_deliberate_public_information(self):
        bluffs = set()
        for variant in "ABCF":
            with self.subTest(variant=variant):
                snapshots = []

                def observe(view, move):
                    self.assertIsNone(view.own_vote)
                    if move.kind is Move.VOTE:
                        self.assertIs(view.phase, Phase.VOTING)
                        snapshots.append(view)

                game = play(variant, seed=31, samples=2, observe=observe)
                self.assertIs(game.phase, Phase.ENDED)
                self.assertTrue(snapshots)
                for view in snapshots:
                    if game.roles[view.seat] is not Role.WOLF:
                        self.assertFalse(any(isinstance(w, Whisper) for w in view.private))
                public = game.view()
                self.assertFalse(public.private)
                self.assertIsInstance(public.events[0], Howl)
                howls = Counter(e.night for e in public.events if isinstance(e, Howl))
                self.assertEqual(howls, {r.night: 1 if r.night == 1 else 2 for r in game.reports})
                speeches = [e for e in public.events if isinstance(e, Speech)]
                self.assertTrue(speeches)
                lines = list(strategy.public_log(public))
                self.assertEqual(len(lines), len(public.events) + 1)
                self.assertFalse(any("潜伏" in line or "噛みたい" in line for line in lines))
                disclosures = set()
                nominations = Counter()
                for event in speeches:
                    if event.nomination is not None:
                        nominations[event.day, event.actor] += 1
                    c = event.claim
                    if not c or c.retract:
                        continue
                    self.assertNotIn((event.actor, c), disclosures)
                    disclosures.add((event.actor, c))
                    if c.role != game.roles[event.actor]:
                        bluffs.add(game.roles[event.actor])
                        if c.role is Role.HUNTER:
                            self.assertIs(game.roles[event.actor], Role.WOLF)
                            self.assertNotEqual(variant, "B")
                            if c.night is not None:
                                self.assertTrue(2 <= c.night < event.day)
                        else:
                            self.assertIn(c.role, (Role.SEER, Role.MEDIUM))
                    elif c.night is not None:
                        private = game.view(event.actor).private
                        self.assertTrue(any(isinstance(a, Action) and a.night == c.night
                                            and a.target == c.target and a.is_wolf == c.is_wolf
                                            for a in private))
                for (day, actor), count in nominations.items():
                    if count == 1:
                        continue
                    self.assertEqual(count, 2)
                    self.assertIs(game.roles[actor], Role.WOLF)
                    first, second = [e for e in speeches if e.day == day and e.actor == actor
                                     and e.nomination is not None]
                    self.assertNotEqual(first.nomination, second.nomination)
                    self.assertIn(f"さっきは席{first.nomination}", second.text)
                wolves = [i for i, r in enumerate(game.roles) if r is Role.WOLF]
                plans = [[w for w in game.view(i).private if isinstance(w, Whisper) and w.night == 1]
                         for i in wolves]
                self.assertEqual(plans[0], plans[1])
                self.assertEqual(len(plans[0]), 1)
                for actor, claim in disclosures:
                    if actor in wolves:
                        if claim.role is Role.HUNTER:
                            self.assertNotEqual(actor, plans[0][0].fake_seer)
                        else:
                            self.assertEqual(actor, plans[0][0].fake_seer)
        self.assertIn(Role.WOLF, bluffs)
        self.assertTrue(bluffs <= {Role.WOLF, Role.MADMAN, Role.SPY, Role.FOX})

    def test_repeatable_pair_with_matching_initial_orders(self):
        result = benchmark.run("A", seed=31, samples=1)
        self.assertEqual(result, benchmark.run("A", seed=31, samples=1))
        silent, talk = result["games"]
        self.assertEqual(silent["roles"], talk["roles"])
        self.assertEqual(silent["nights"][0], talk["nights"][0])
        self.assertFalse(silent["claims"] or silent["nominations"] or silent["whispers"])
        self.assertTrue(talk["claims"] and talk["whispers"])
        pair = result["summary"]["A"]["paired"]
        self.assertEqual(pair["first_vote_changes"]["total"], len(talk["ballots"][0]["votes"]))
