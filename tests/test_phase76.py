from dataclasses import replace
from importlib.util import find_spec
import json
from pathlib import Path
import unittest

from momokuri import Role, infer
from momokuri._model76 import VOTE_WEIGHTS
from momokuri.events import Ballot
from momokuri.learning import features, vote_distribution, snapshot, review
from momokuri.perspective import perspective
from momokuri.record import PHASE68, Record
from tests.test_phase47 import opening


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.g = opening()
        self.g.open_voting()
        self.v = self.g.view()
        self.before = perspective(self.v, learned=False)
        self.x = features(self.v,self.before,infer(self.v))

    def test_public_only_before_reveal(self):
        v = self.v
        for bad in (self.g.view(1), replace(v,own_vote=2), replace(v,round=2),
                    replace(v,events=v.events+(Ballot(v.day,1,(),None),))):
            with self.assertRaises(ValueError):
                features(bad,self.before,infer(v))
        self.g.vote(1,3)
        board = perspective(self.g.view(1), learned=True)
        self.assertEqual(board,perspective(self.g.view(3),learned=True))
        self.assertEqual(board,perspective(v,learned=True))

    def test_mask_zero_residual_and_simplex(self):
        x = self.x
        for i,a in enumerate(x["ids"]):
            prior = vote_distribution(x,i,[0.]*len(VOTE_WEIGHTS))
            for j,b in enumerate(x["ids"]):
                self.assertAlmostEqual(prior[j], self.before.observer(a).votes[b])
            fitted = vote_distribution(x,i,VOTE_WEIGHTS)
            self.assertAlmostEqual(sum(fitted),1)
            self.assertEqual(fitted[i],0)
            with self.assertRaises(ValueError):
                vote_distribution(x,i,VOTE_WEIGHTS[:-1])

    def test_version_caches_and_human(self):
        old = Record(variant="C",seed=1,human=1,version=PHASE68)
        new = Record(variant="C",seed=1,human=1)
        v = replace(self.v,participant=1)
        before = old._run(perspective,v)
        after = new._run(perspective,v)
        self.assertEqual(before,old._run(perspective,v))
        self.assertNotEqual(before.pressure,after.pressure)
        self.assertEqual(before.observer(1),after.observer(1))
        self.assertAlmostEqual(sum(after.pressure),len(v.alive))
        for i in v.alive:
            self.assertEqual(before.observer(i).suspicion,after.observer(i).suspicion)
            self.assertEqual(before.observer(i).trust,after.observer(i).trust)
        self.assertEqual(old._run(perspective,replace(v,round=2)),
                         new._run(perspective,replace(v,round=2)))

    def test_review_scores_only_first_ballot(self):
        v = replace(self.v,participant=1)
        saved = snapshot(v)
        ids = sorted(v.alive)
        first = dict(zip(ids,ids[1:]+ids[:1]))
        events = (Ballot(v.day,1,tuple(first.items()),None),
                  Ballot(v.day,2,tuple(zip(ids,ids[2:]+ids[:2])),None))
        rows = review(events,saved)["rows"]
        self.assertEqual({r["actor"]:r["actual"] for r in rows},dict(list(first.items())[1:]))
        for row in rows:
            self.assertTrue(0 <= row["after"]["brier"] <= 2)

    def test_research_policy_only_uses_actor_view_and_updates_memory(self):
        from examples.evolve76 import rerank
        r = Record(variant="C",seed=3,human=None,samples=1)
        view = self.g.view(1)
        choice = r._run(r.session._choice,view)
        changed = r._run(rerank,view,choice,[0.]*len(VOTE_WEIGHTS)+[-1.,0.])
        self.assertNotEqual(choice.target,changed.target)
        self.assertEqual(changed.target,changed.memory.target)
        self.assertEqual(choice.target,choice.memory.target)


@unittest.skipUnless(find_spec("numpy"), "offline training dependency")
class ResearchTests(unittest.TestCase):
    def test_intervention_and_tie(self):
        from examples.learn import payoffs
        v,w = Role.VILLAGER,Role.WOLF
        # Seat 1 can either complete a tie, or execute wolf 3.
        self.assertEqual(payoffs((v,v,v,w),[1,2,3],[2,3,1],0),[0,1])
        self.assertEqual(payoffs((v,v,v,w),[1,2,3],[3,1,2],0),[-1,0])

    def test_disjoint(self):
        from examples.learn import partitions
        rows = [dict(seed=i) for i in range(12)]
        self.assertEqual(partitions(rows,(4,4,4))[1],rows[4:8])
        with self.assertRaises(ValueError):
            partitions(rows[:-1]+rows[:1],(4,4,4))
        with self.assertRaises(ValueError):
            partitions(rows,(5,3,4))

    def test_held_out_vote_labels_do_not_select_weights(self):
        from examples.learn import select, audit
        g = opening()
        g.open_voting()
        v = g.view()
        x = features(v,perspective(v),infer(v))
        ids = x["ids"]
        def games(n):
            return [dict(roles=g.roles,rounds=[dict(x=x,votes=ids[n:]+ids[:n])]) for _ in range(4)]
        candidate = select(games(1),games(1),"vote")
        frozen = json.dumps(candidate)
        a = audit(candidate,games(1),"vote")
        b = audit(candidate,games(2),"vote")
        self.assertNotEqual(a["after"],b["after"])
        self.assertEqual(json.dumps(candidate),frozen)

    def test_release_matches_report_and_negative_gate_disables(self):
        from examples.learn import frozen
        root = Path(__file__).resolve().parents[1]
        d = json.loads((root/"docs/metrics76.json").read_text())
        self.assertEqual(frozen(d),(root/"momokuri/_model76.py").read_text())
        d["test"]["vote"]["passed"] = False
        self.assertIn("VOTE_ENABLED = False",frozen(d))
