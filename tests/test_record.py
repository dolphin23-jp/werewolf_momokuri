"""Journal round-trips, seat-local replay and atomic browser imports."""

import json
import unittest
from unittest.mock import patch

from momokuri.record import Record, _checksum
from web import bridge


def wire(data):
    return json.loads(json.dumps(data, ensure_ascii=False, allow_nan=False))


def seer():
    return Record(variant="B", seed=0, human=1, requested="seer", samples=1)


def advance(record):
    state = record.session.state()
    if state["need"]:
        kind = "vote" if state["need"] == "vote" else "night"
        return {"type": kind, "target": state["targets"][0]}
    if state["phase"] == "day" and state["human"] in state["alive"]:
        return {"type": "end_day"}
    return {"type": "step"}


class RecordTests(unittest.TestCase):
    def test_resume_after_sealed_vote_matches_uninterrupted_finish_and_review(self):
        original = seer()
        original.act({"type": "night", "target": 2})
        reading, = original.session.state()["private"]
        original.act({"type": "claim", "role": "seer", "night": 1, "target": 2,
                      "is_wolf": reading["is_wolf"]})
        original.act({"type": "claim", "role": "seer", "retract": True})
        original.act({"type": "vote", "target": 2})
        save = wire(original.export())
        progress = []
        resumed = Record.restore(save, lambda i, n: progress.append((i, n)))
        self.assertTrue(progress)
        self.assertEqual(resumed.session.state()["own_vote"], 2)
        self.assertEqual(wire(resumed.session.state()), wire(original.session.state()))
        with self.assertRaises(ValueError):
            resumed.frame(0, seat=2, reveal=True)
        for command in (None, {"type": "vote", "target": 3}, {"type": "pov", "seat": 2}):
            with self.assertRaises(ValueError):
                resumed.act(command)
            self.assertEqual(wire(resumed.export()), save)

        for _ in range(200):
            if original.session.state()["outcome"]:
                break
            command = advance(original)
            original.act(command)
            resumed.act(command)
            self.assertEqual(wire(original.session.state()), wire(resumed.session.state()))
        result = original.session.state()
        self.assertTrue(result["review"]["decisions"])
        self.assertEqual(original.export(), resumed.export())

        # A private vote adds no replay step. Claims, including withdrawals,
        # belong only to their own prefix. A later ballot cannot leak backwards.
        self.assertFalse(resumed.frame(0, 1)["private"])
        self.assertEqual(resumed.frame(1, 1)["private"], [reading])
        self.assertEqual(resumed.frame(2)["claims"][1], "seer")
        self.assertIsNone(resumed.frame(3)["claims"][1])
        voting = resumed.frame(4)
        self.assertEqual(voting["phase"], "voting")
        self.assertFalse(any(e["type"] == "ballot" for e in voting["events"]))
        first = resumed.frame(5)["events"][-1]
        self.assertEqual((first["type"], dict(first["votes"])[1]), ("ballot", 2))
        self.assertEqual(voting["roles"], [None] * 10)
        self.assertFalse(voting["private"])
        self.assertIsNone(voting["review"])
        self.assertEqual(resumed.frame(4, 1)["roles"].count(None), 9)
        self.assertEqual(resumed.frame(4, reveal=True)["roles"], result["roles"])
        wolf = result["roles"].index("wolf")
        self.assertEqual(resumed.frame(1, wolf)["roles"].count("wolf"), 2)
        self.assertFalse(resumed.frame(0, wolf)["private"])
        self.assertTrue(any(e["type"] == "whisper" for e in resumed.frame(1, wolf)["private"]))
        voting["replay"]["chapters"][0]["index"] = 999
        self.assertEqual(resumed.frame(0)["replay"]["chapters"][0]["index"], 0)
        with self.assertRaises(ValueError):
            resumed.frame(0, reveal="false")
        last = voting["replay"]["last"]
        self.assertEqual(resumed.frame(last)["outcome"], result["outcome"])
        self.assertEqual(resumed.frame(last)["events"], result["events"])
        for index in (-1, True, last + 1):
            with self.assertRaises(ValueError):
                resumed.frame(index)
        resumed.act({"type": "pov", "seat": wolf})
        complete = Record.restore(wire(resumed.export()))
        self.assertEqual(complete.session.state(), resumed.session.state())
        self.assertEqual(complete.frame(1, 1), original.frame(1, 1))

    def test_public_position_cannot_identify_private_action_counts(self):
        games = [Record(variant="B", seed=seed, human=None, samples=1) for seed in (1, 2)]
        for game in games:
            game.act({"type": "step"})
        left, right = games
        self.assertEqual(left.session.state(), right.session.state())
        self.assertNotEqual(left.session.game.roles, right.session.game.roles)
        self.assertEqual(left.export()["position"], right.export()["position"])

    def test_observer_can_resume_in_one_seat_and_return_to_public_view(self):
        watch = Record(variant="B", seed=1, human=None, samples=1)
        watch.act({"type": "step"})
        public = watch.session.state()
        self.assertEqual(public["roles"], [None] * 10)
        self.assertFalse(public["private"])
        watch.act({"type": "pov", "seat": 2})
        personal = watch.session.state()
        self.assertIsNotNone(personal["roles"][2])
        saved = wire(watch.export())
        self.assertEqual(saved["actions"], [{"type": "step"}])
        loaded = Record.restore(saved)
        self.assertEqual(loaded.session.state(), personal)
        loaded.act({"type": "pov", "seat": None})
        self.assertEqual(loaded.session.state(), public)

    def test_private_pack_plan_survives_save_but_does_not_enter_public_log(self):
        wolf = Record(variant="B", seed=0, human=1, requested="wolf", samples=1)
        wolf.act({"type": "whisper", "text": "二人で対立しよう", "play": "feud"})
        loaded = Record.restore(wire(wolf.export()))
        state = loaded.session.state()
        self.assertEqual(state["roles"].count("wolf"), 2)
        self.assertEqual(state["private"][-1]["play"], "feud")
        self.assertNotIn("二人で対立しよう", str(state["events"]))
        with self.assertRaises(ValueError):
            loaded.act({"type": "pov", "seat": None})

    def test_absent_spy_stays_locked_to_own_view(self):
        spy = Record(variant="F", seed=0, human=1, requested="spy", samples=1)
        spy.act({"type": "step"})
        spy.act({"type": "end_day"})
        while spy.session.state()["need"] == "vote":
            spy.act(advance(spy))
        if spy.session.state()["need"] == "depart":
            spy.act({"type": "night", "target": 1})
        loaded = Record.restore(wire(spy.export()))
        state = loaded.session.state()
        self.assertNotIn(1, state["alive"])
        self.assertIsNone(state["outcome"])
        self.assertEqual(state["roles"].count(None), 7)
        self.assertFalse(any(e["type"] == "whisper" for e in state["private"]))
        with self.assertRaises(ValueError):
            loaded.act({"type": "pov", "seat": 4})

    @patch.object(bridge, "_record", None)
    def test_failed_browser_restore_keeps_last_good_state_and_can_continue(self):
        def send(**command):
            return json.loads(bridge.dispatch(json.dumps(command)))

        send(type="start", **seer().setup)
        current = send(type="night", target=2)
        save = current["record"]
        with self.assertRaises(ValueError):
            send(type="restore", record={**save, "checksum": "wrong"})
        # Even a well-formed checksum does not authorize imported state or
        # illegal commands. Some failures occur after replaying a valid prefix.
        for changes in (
            {"format": "other"}, {"roles": ["wolf"] * 10}, {"position": []},
            {"setup": {**save["setup"], "samples": True}}, {"pov": 2},
            {"actions": [None]}, {"actions": [{"type": "night", "target": False}]},
            {"actions": [{"type": "step", "roles": []}]},
            {"actions": save["actions"] + [{"type": "night", "target": 3}]},
        ):
            with self.subTest(changes=changes):
                bad = {**save, **changes}
                del bad["checksum"]
                bad["checksum"] = _checksum(bad)
                with self.assertRaises(ValueError):
                    send(type="restore", record=bad)
                self.assertEqual(send(type="result"), current)
        self.assertEqual(send(type="restore", record=save), current)
        self.assertEqual(send(type="end_day")["state"]["phase"], "voting")
