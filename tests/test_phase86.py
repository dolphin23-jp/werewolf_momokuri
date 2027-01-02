import unittest
from importlib.util import find_spec

from examples.lab86 import arena, feedback
from examples.lab86.scenes import checkpoint
from examples.lab86.trial import play
from momokuri.record import Record


class MatchedStudy(unittest.TestCase):
    def test_fork_isolation_and_coverage(self):
        root, _ = arena.position(870000, "A", 0)
        snapshot = root.view(1)
        other = arena.fork(root)
        for k in ("_events", "reports", "_silent", "_votes"):
            self.assertIsNot(getattr(root, k), getattr(other, k))
        for k in ("_private", "_memory"):
            for a, b in zip(getattr(root, k), getattr(other, k)):
                self.assertIsNot(a, b)
        state = root._night_rng.getstate()
        other._night_rng.random()
        other.open_voting()
        self.assertEqual(state, root._night_rng.getstate())
        self.assertEqual(root.view(1), snapshot)
        data = arena.branches(870000, 0)
        self.assertEqual(data, arena.branches(870000, 0))
        self.assertEqual(
            [a[:2] for a in data["arms"]],
            [[t, s] for t in sorted(snapshot.alive - {1}) for s in (0, 1)],
        )
        for target, _, _, _, votes in data["arms"]:
            self.assertEqual(dict(votes)[1], target)

    @unittest.skipUnless(find_spec("torch") and find_spec("numpy"), "research dependencies")
    def test_outcomes_and_seeds_not_features(self):
        from examples.lab86.strategy import features

        d = arena.branches(870000, 0)
        prefix = {k: d[k] for k in ("events", "variant", "alive", "day")}
        for tensor in features([prefix, d]):
            self.assertTrue(tensor[0].equal(tensor[1]))

    def test_time_control_and_replay(self):
        root = checkpoint("A", 861000, 2, 1)
        before = root.export()
        for kind in ("neutral", "declare"):
            r, out = play(root, 3, kind, runs=3)
            self.assertEqual(out["cost"], 15)
            self.assertEqual(out["votes"][1], 3)
            self.assertEqual(len(out["endings"]), 3)
            self.assertEqual(root.export(), before)
            self.assertEqual(Record.restore(r.export()).export(), r.export())
        with self.assertRaises(ValueError):
            play(root, 1, "quiet")

    def test_only_blind_choices_are_learned(self):
        pref = {"2": [1.0] * len(feedback.FIELDS), "3": [0.0] * len(feedback.FIELDS)}
        queue = dict(id="study", cases=[dict(key=k, pref=pref) for k in range(5)])
        rows = [
            dict(
                key=k,
                target=2 if k != 3 else -1,
                confidence=2,
                mode="other" if k == 4 else "declare",
                blind=k != 1,
                exclude=k == 2,
            )
            for k in range(5)
        ]
        raw = dict(format=feedback.VERSION, queue="study", answers=rows)
        trained = feedback.fit(queue, raw)
        self.assertEqual(trained["model"]["used"], 2)
        self.assertEqual(trained["model"]["voiced"], 1)
        self.assertEqual(trained["excluded"], 3)
        self.assertEqual(feedback.predict(pref, trained["model"]), (2, True))
        self.assertEqual([x["key"] for x in trained["leave_one_out"]], [0, 4])
        follow = dict(id="later", cases=[dict(key=5, pref=pref, sample="random", mentor=2)])
        other = dict(
            format=feedback.VERSION,
            queue="later",
            answers=[rows[0] | dict(key=5, reactions={"1-5": "follow"})],
        )
        combined = feedback.fit(follow, other, [(queue, raw)])
        self.assertEqual(combined["model"]["used"], 3)
        self.assertEqual(combined["reactions"]["random"]["1-5"]["follow"], 1)
        self.assertEqual(combined["prior_predictions"][0]["predicted"], 2)
        with self.assertRaises(ValueError):
            feedback.fit(queue, raw, [(queue, raw)])
        for invalid in (dict(queue="wrong"), dict(answers=rows + rows), dict(format="old")):
            with self.assertRaises(ValueError):
                feedback.fit(queue, raw | invalid)
