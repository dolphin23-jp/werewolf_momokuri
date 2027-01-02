from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from examples.lab81.fast import simulate
from momokuri._model81 import MODEL
from momokuri.events import Ballot, Dawn, Phase
from momokuri.neural import predict, correct, observe, review
from momokuri.perspective import perspective
from momokuri.public_graph import encode, EDGES
from tests.test_phase47 import opening


class PublicGraphTests(unittest.TestCase):
    def setUp(self):
        self.g = opening()
        self.g.open_voting()
        self.v = self.g.view()
        self.x = encode(self.v)

    def test_no_secret_or_future_input(self):
        v = self.v
        for invalid in (self.g.view(1),replace(v,round=2),replace(v,own_vote=1),
                        replace(v,events=v.events+(Dawn(v.day+1,(),None),)),
                        replace(v,events=v.events+(Ballot(v.day,1,(),None),))):
            with self.assertRaises(ValueError):
                encode(invalid)
        self.g.vote(1,2)
        self.assertEqual(self.x,encode(self.g.view()))
        self.assertEqual(self.x,encode(replace(v,participant=1)))

    def test_two_wolves_and_legal_ballots(self):
        r = predict(self.x,MODEL)
        self.assertAlmostEqual(sum(r["wolf"]),2)
        self.assertEqual(r["wolf"][0],0)
        for i,row in enumerate(r["vote"]):
            self.assertAlmostEqual(sum(row),1)
            for j,p in enumerate(row):
                if j==i or j not in self.v.alive:
                    self.assertEqual(p,0.)

    def test_permutation(self):
        order = [0,3,6,9,2,5,8,1,4,7]
        n,e = self.x
        a = predict(self.x,MODEL)
        b = predict(([n[i] for i in order],[[e[i][j] for j in order] for i in order]),MODEL)
        for i,x in enumerate(order):
            self.assertAlmostEqual(a["wolf"][x],b["wolf"][i])
            for j,y in enumerate(order):
                self.assertAlmostEqual(a["vote"][x][y],b["vote"][i][j])

    def test_unseen_feature_is_not_random_evidence(self):
        n,e = self.x
        index = EDGES.index("ask")
        self.assertEqual(MODEL["limits"]["edge"][index],0)
        before = predict(self.x,MODEL)
        e[1][2][index] = 30
        self.assertEqual(before,predict((n,e),MODEL))

    def test_terminating_diverse_games(self):
        for j,v in enumerate("ABCF"):
            for style in (0,1):
                seed = 900000+j+style*4
                x = simulate(v,seed,style)
                self.assertEqual(x,simulate(v,seed,style))
                rounds,votes,roles,side = x
                self.assertTrue(rounds)
                self.assertEqual(len(rounds),len(votes))
                for (n,_),turn in zip(rounds,votes):
                    self.assertEqual(sorted(turn),[i for i,row in enumerate(n) if row[0]])
                    self.assertTrue(all(i!=t and t in turn for i,t in turn.items()))

    def test_predict_before_answer_and_omit_human(self):
        board = perspective(self.v,learned=True)
        row = observe(self.v,board,board.public_wolf,1)
        self.assertTrue(all(v["actor"]!=1 and "actual" not in v for v in row["votes"]))
        votes = tuple((i,1 if i!=1 else 2) for i in sorted(self.v.alive))
        d = review([row],[Ballot(self.v.day,1,votes,1)],self.g.roles)["days"][0]
        self.assertTrue(all(v["actual"]==1 for v in d["votes"]))
        self.assertEqual(len(d["scores"]),3)

    def test_adaptation_keeps_zeros(self):
        from momokuri._adapt81 import HEAD
        a = predict(self.x,MODEL)
        p = correct(self.x,a,[0.,1.]+[.2]*8,a["vote"],HEAD)
        self.assertEqual(p["wolf"][:2],[0.,1.])
        for i,v in enumerate(p["vote"]):
            self.assertEqual(v[i],0.)
            self.assertAlmostEqual(sum(v),1.)


@unittest.skipUnless(find_spec("torch") and find_spec("numpy"),"optional training environment")
class OfflineTests(unittest.TestCase):
    def test_cpu_export_parity(self):
        import torch
        from examples.lab81.train import Model,MEMBER
        m = Model()
        m.load_state_dict({k:torch.tensor(v) for k,v in MODEL["weights"].items()})
        graph = simulate("F",901003,1)[0][-1]
        n,e = [torch.tensor([v],dtype=torch.float32).minimum(torch.tensor(MODEL["limits"][k]))
               for v,k in zip(graph,("node","edge"))]
        with torch.no_grad():
            p,q = m(n,e)
            w = p.softmax(-1)@MEMBER
        other = predict(graph,MODEL)
        self.assertLess(float((torch.tensor(other["vote"])-q.softmax(-1)[0]).abs().max()),1e-5)
        self.assertLess(float((torch.tensor(other["wolf"])-w[0]).abs().max()),1e-5)

    def test_restart_and_integrity(self):
        from examples.lab81.gather import gather
        from examples.lab81.train import manifest,read
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = folder,903000,[8,8,8],8,1
            a = gather(*args)
            b = gather(*args)
            self.assertEqual((a["new_games"],b["new_games"]),(24,0))
            groups = manifest(folder)
            seeds = [set(read(tasks[0])[-1].tolist()) for tasks in groups.values()]
            self.assertEqual(len(set.union(*seeds)),24)
            path = groups["test"][0][0]
            path.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                manifest(folder)
            self.assertEqual(gather(*args)["new_games"],8)
            with self.assertRaises(ValueError):
                gather(folder,903008,[8,8,8],8,1)
