import json
import unittest
from copy import deepcopy

from examples import debate, spy
from examples.benchmark import _record, _summary
from examples.evaluate_votes import _snapshots
from momokuri import Claim, Role, propose_rebuttal, vote_reasons
from tests.test_game import execute


def recorded_reply():
    game = debate.position()
    game.speak(6, "昨日の投票を見直したい。")
    game.nominate(7, 3, "今日は席3かな。もう少し考えを聞かせて。")
    game.claim(5, Claim(Role.MEDIUM))
    for seat in (1, 2, 3, 5):
        game.silence(seat)
    game.challenge(3, vote_reasons(game.view().events)[0])
    game.rebut(1, propose_rebuttal(game.view(1)))
    after_reply = game.view(1)
    game.speak(3, "答えてくれてありがとう。")
    before_vote = game.view()
    execute(game, 1)
    game.resolve_night(attack=3)
    execute(game, 2)
    return json.loads(json.dumps(_record(game, 0, "talk"))), after_reply, before_vote


class RebuttalReplayTests(unittest.TestCase):
    def test_original_order_clock_and_callback_before_next_speech(self):
        row, after_reply, before_vote = recorded_reply()
        reply = row["rebuttals"][0]
        self.assertEqual((reply["day"], reply["actor"], reply["reply_to"]), (3, 1, 4))
        observed = []

        def observe(game, event):
            observed.append((game.view(event.actor), event))

        days = list(_snapshots(row, on_rebuttal=observe))
        self.assertEqual(observed, [(after_reply, after_reply.events[-1])])
        self.assertEqual(days[0], before_vote)
        self.assertEqual(_summary([row])["rebuttal_kinds"], {reply["kind"]: 1})
        self.assertEqual(_summary([row])["games_with_rebuttals"]["rate"], 1)

    def test_reject_broken_link_text_or_clock(self):
        original, _, _ = recorded_reply()
        for change in ("reply_to", "text", "minutes", "speech_order"):
            row = deepcopy(original)
            if change == "reply_to":
                row["rebuttals"][0]["reply_to"] = 1  # Free speech, not a challenge.
            elif change == "text":
                row["rebuttals"][0]["text"] += "!"
            elif change == "minutes":
                row["speech_order"][0][3] += 15
            else:
                del row["speech_order"]
            callbacks = []
            with self.subTest(change=change), self.assertRaises(ValueError):
                list(_snapshots(row, on_rebuttal=lambda *_: callbacks.append(True)))
            self.assertFalse(callbacks)

    def test_later_reply_counts_the_first_reply_in_its_ordinal(self):
        game = debate.position()
        game.claim(5, Claim(Role.SEER, 1, 2, False))
        game.challenge(3, vote_reasons(game.view().events)[0])
        game.rebut(1, propose_rebuttal(game.view(1)))
        game.nominate(7, 2, "席2に入れたい。")
        game.rebut(2, propose_rebuttal(game.view(2)))
        before_vote = game.view()
        execute(game, 1)
        game.resolve_night(attack=3)
        execute(game, 2)
        row = json.loads(json.dumps(_record(game, 0, "talk")))
        self.assertEqual([r["reply_to"] for r in row["rebuttals"]], [2, 4])
        self.assertEqual(row["rebuttals"][1]["source"], 5)
        self.assertEqual(list(_snapshots(row))[0], before_vote)

    def test_legacy_game_without_replies(self):
        row = _record(spy.play(True), 42, "talk")
        self.assertNotIn("speech_order", row)
        del row["rebuttals"], row["arguments"]
        self.assertEqual(_summary([row])["rebuttals"], 0)
        self.assertEqual(len(list(_snapshots(row, on_rebuttal=lambda *_: self.fail()))), 1)
