"""Browser-facing contract. The simulations drive the same actions as a client."""

import json
import unittest

from momokuri import Role
from momokuri.session import Session


def snapshot(session):
    return json.loads(json.dumps(session.state(), ensure_ascii=False, allow_nan=False))


class SessionTests(unittest.TestCase):
    def play(self, session):
        state = snapshot(session)
        for _ in range(300):
            if state["outcome"]:
                break
            self.assertIsNone(state["review"])
            need = state["need"]
            if need is not None:
                action = {"type": "vote" if need == "vote" else "night", "target": state["targets"][0]}
            elif state["discussion_done"]:
                action = {"type": "end_day"}
            else:
                action = {"type": "step"}
            session.act(action)
            next_state = snapshot(session)
            if state["phase"] == "day" and action["type"] == "step":
                extra = next_state["events"][len(state["events"]):]
                self.assertLessEqual(len(extra), 1)
                if extra:
                    self.assertNotEqual(extra[0]["actor"], session.human)
            state = next_state
        self.assertEqual(state["phase"], "ended")
        self.assertTrue(all(state["roles"]))
        decisions = state["review"]["decisions"]
        self.assertTrue(any(d["kind"] == "vote" and d["perspective"] for d in decisions))
        self.assertFalse(any(d["actor"] == session.human for d in decisions))
        self.assertEqual(state["review"]["reports"][0]["attack"], 0)
        session.act({"type": "pov", "seat": state["roles"].index("seer")})
        self.assertTrue(any(e.get("ability") == "divine" for e in snapshot(session)["private"]))

    def test_observer_and_participant_finish_all_variants(self):
        for variant, role in zip("ABCF", ("seer", "wolf", "magician", "spy")):
            for human in (None, 1):
                with self.subTest(variant=variant, human=human):
                    self.play(Session(variant, seed=0, human=human, samples=1,
                                      requested=role if human else None))

    def test_seat_privacy_and_pause_for_seer(self):
        s = Session(requested=Role.SEER, samples=1)
        initial = snapshot(s)
        self.assertEqual(initial["need"], "divine")
        self.assertEqual(initial["roles"].count(None), 9)
        for action in ({"type": "step"}, {"type": "night", "target": 1},
                       {"type": "pov", "seat": 3}, {"type": "whisper", "text": "秘密"}):
            with self.assertRaises(ValueError):
                s.act(action)
            self.assertEqual(snapshot(s), initial)
        s.act({"type": "night", "target": 2})
        reading, = snapshot(s)["private"]
        s.act({"type": "claim", "role": "seer", "night": 1, "target": 2,
               "is_wolf": reading["is_wolf"]})
        self.assertEqual(snapshot(s)["claims"][1], "seer")
        s.act({"type": "claim", "role": "seer", "retract": True})
        self.assertIsNone(snapshot(s)["claims"][1])
        target = snapshot(s)["targets"][0]
        s.act({"type": "vote", "target": target})
        s.act({"type": "end_day"})
        self.assertIsNone(snapshot(s)["need"])
        s.act({"type": "step"})
        self.assertTrue(any(e["type"] == "ballot" for e in snapshot(s)["events"]))

    def test_observer_switches_and_private_pack_messages(self):
        s = Session("B", requested="wolf", samples=1)
        partner = next(i for i, r in enumerate(snapshot(s)["roles"]) if r == "wolf" and i != 1)
        s.act({"type": "whisper", "text": "任せたよ", "fake_seer": partner, "play": "feud"})
        self.assertEqual(snapshot(s)["private"][-1]["play"], "feud")
        self.assertNotIn("任せたよ", str(snapshot(s)["events"]))
        watch = Session("B", human=None, samples=1)
        watch.act({"type": "step"})
        public = snapshot(watch)
        self.assertEqual(public["roles"], [None] * 10)
        self.assertFalse(public["private"])
        watch.act({"type": "pov", "seat": watch.game.roles.index(Role.WOLF)})
        self.assertEqual(snapshot(watch)["roles"].count("wolf"), 2)
        self.assertTrue(snapshot(watch)["private"])
        with self.assertRaises(ValueError):
            watch.act({"type": "speak", "text": "観戦席"})
        watch.act({"type": "pov", "seat": None})
        self.assertEqual(snapshot(watch), public)

    def agreed_divination(self, runoff):
        """A real conversation, early close, first ballot and the agreed night action."""
        s = Session("A", seed=1, requested="villager", samples=1)
        s.act({"type": "step"})
        for _ in range(10):
            if snapshot(s)["claims"][6] == "seer":
                break
            s.act({"type": "step"})
        s.act({"type": "speak", "text": "席6、席1を占って"})
        s.act({"type": "step"})
        answer = snapshot(s)["events"][-1]
        self.assertEqual((answer["actor"], answer["dialogue"]["kind"]), (6, "agree"))
        s.act({"type": "end_day"})
        for index in range(4):
            if snapshot(s)["phase"] != "voting":
                break
            s.act({"type": "vote", "target": 9 if index == 0 else runoff})
        s.act({"type": "step"})
        return s

    def test_executed_seer_cannot_honor_request(self):
        s = self.agreed_divination(9)
        self.assertNotIn(6, s.game.alive)
        self.assertNotIn(6, dict(s.game.reports[1].divinations))

    def test_human_requests_divination_and_ai_follows_through(self):
        s = self.agreed_divination(5)
        self.assertIn((6, 1), s.game.reports[1].divinations)
        self.assertFalse(snapshot(s)["private"])
