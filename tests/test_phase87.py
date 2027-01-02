import unittest

from examples.lab87 import disclosure, order, run


class ReducedGames(unittest.TestCase):
    def test_signal(self):
        self.assertAlmostEqual(disclosure(7)[7], 6/7)
        self.assertAlmostEqual(disclosure(7)[1], 2/7)
        self.assertEqual(order(3)["name/reveal"], 1/3)
        self.assertEqual(order(1)["name/reveal"], 1)

    def test_reports(self):
        cases = run()["compatible"]
        for n in cases:
            self.assertFalse(cases[n]["reader/rival"])
            self.assertEqual({w for _,w in cases[n]["public"]}, {True,False})
        self.assertFalse(cases[1]["self/rival"])
        self.assertTrue(cases[2]["self/rival"])

    def test_plans(self):
        d = run([dict(id="candidate",source="human",actions=["claim","claim"])])
        for fake in ("wolf","madman"):
            self.assertEqual(d["plans"]["candidate"][fake]["pp_or_worse"],0)
            self.assertGreater(d["plans"]["other,claim"][fake]["pp_or_worse"],0)
        with self.assertRaises(ValueError):
            run([dict(id="claim,claim",source="llm",actions=["other","other"])])
