"""Regression boards from the Phase 15 playtest and privacy checks."""
import json
import unittest
from dataclasses import replace
from random import Random

from momokuri import (Claim, DialogueKind as K, Game, Preference, Role, converse, decide,
                      parse_dialogue, propose_dialogue, propose_plan)
from momokuri.events import Ballot, VoteMemory
from momokuri.record import Record, PREVIOUS
from momokuri.strategy import _rank
from tests.test_game import B, execute, swap
from web import bridge


def opening():
    g = Game("B", roles=swap(B, 0, 3))
    g.resolve_night(divinations={4: 1})
    return g


class BallotTests(unittest.TestCase):
    def test_noel_and_the_two_pledges(self):
        for version, expected in ((PREVIOUS, [7, 8, 7]), (None, [9, 9, 9])):
            r = Record(variant="B", seed=2101, human=None,
                       **({"version": version} if version else {}))
            while not any(isinstance(e, Ballot) for e in r.session.game.view().events):
                r.act({"type": "step"})
            votes = dict(next(e for e in r.session.game.view().events if isinstance(e, Ballot)).votes)
            self.assertEqual([votes[i] for i in (2, 4, 6)], expected)
            self.assertIsNone(r.session.state()["review"])

    def test_private_black_not_overridden_by_promise_or_noise(self):
        g = opening()
        g.nominate(4, 7, "席7を吊りたい。")
        for seed in range(6):
            d = decide(g.view(4), samples=1, seed=seed)
            self.assertEqual((d.target, d.criterion), (1, "certain"))
            self.assertNotIn("占い", d.memory.account)
        g.claim(4, Claim(Role.SEER, 1, 1, True))
        self.assertNotEqual(decide(g.view(3), samples=1).criterion, "certain")

    def test_keep_close_pledge_but_not_when_clearly_losing(self):
        win, loss = Preference.WIN, Preference.LOSS
        result = {1: [win] * 4 + [loss] * 4, 2: [win] * 3 + [loss] * 5}
        def choose():
            return _rank(result, {1: .7, 2: .2}, Random(0), declared=2, promise=True)[0][0].target
        self.assertEqual(choose(), 2)
        result[2] = [loss] * 8
        self.assertEqual(choose(), 1)

    def test_memory_tracks_actual_round_and_never_leaks(self):
        g = opening()
        g.nominate(1, 7, "席7を吊りたい。")
        g.open_voting()
        note = VoteMemory(2, 1, 8, 7, "秘密の狼仲間", "票が集まると思ったよ。", True)
        with self.assertRaises(ValueError):
            g.vote(1, 8, memory=replace(note, target=3))
        g.vote(1, 8, memory=note)
        self.assertEqual(g.view(1).vote_memory, (note,))
        self.assertFalse(g.view().vote_memory)
        self.assertFalse(g.view(2).vote_memory)
        for i in range(2, 10):
            g.vote(i, 8 if i != 8 else 1)
        g.resolve_night(attack=5, divinations={4: 2})
        converse(g, 3, "席1、昨日の投票理由は？")
        converse(g, 1, propose_dialogue(g.view(1)))
        answer = g.view().events[-1]
        self.assertIn(note.account, answer.text)
        self.assertIn("席7", answer.text)
        self.assertNotIn(note.private_reason, answer.text)
        self.assertIsNone(answer.nomination)

    def test_wolf_can_mask_a_partner_vote(self):
        g = opening()
        g.nominate(1, 2, "席2を吊りたい。")
        d = decide(g.view(1), seed=0, samples=1)
        self.assertTrue(d.memory.cover)
        self.assertNotIn("仲間", d.memory.account)
        self.assertNotIn("%", d.memory.account)

    def test_three_survivors_compare_the_previous_ballot(self):
        g = opening()
        for victim, attack in ((2, 7), (4, 8), (5, 9)):
            execute(g, victim)
            g.resolve_night(attack=attack, divinations={4: 1} if 4 in g.alive else {})
        p = propose_plan(g.view(3))
        self.assertIn(p.target, (1, 6))
        self.assertIn("昨日", p.text)
        converse(g, 6, "席3、今日どこ吊りたい？")
        answer = propose_dialogue(g.view(3))
        self.assertEqual(answer.target, p.target)


class ConversationTests(unittest.TestCase):
    def test_phrasing_and_denials(self):
        v = opening().view(1)
        for text, kind in (("席2、今一番怪しいのは誰？", K.ASK),
                           ("席2、今日どこ吊りたい？", K.ASK),
                           ("席2、席3ってどう見てる？", K.OPINION),
                           ("席3が怪しい", K.SUSPECT),
                           ("席3が怪しいから吊りたい", K.NOMINATE),
                           ("席3に投票するつもり", K.NOMINATE),
                           ("席2、昨日なんで席3に入れたの？", K.BALLOT)):
            self.assertEqual(parse_dialogue(v, text).kind, kind)
        for text in ("席3に投票するつもりはない", "席3が怪しいから吊りたい？",
                     "席3は怪しくない", "席3に入れるのは反対", "『席3に投票するつもり』"):
            self.assertIsNone(parse_dialogue(v, text))

    def test_preview_is_read_only(self):
        prior = bridge._record
        self.addCleanup(setattr, bridge, "_record", prior)
        r = bridge._record = Record(variant="B", seed=2201, human=1, requested="villager")
        r.act({"type": "step"})
        before = r.export()
        def preview(text):
            return json.loads(bridge.dispatch(json.dumps(dict(type="interpret", serial=3, text=text))))["preview"]
        self.assertEqual(preview("席2、席3ってどう見てる？"), dict(kind="opinion", to=2, target=3))
        self.assertFalse(preview("席3は怪しくない"))
        self.assertIn("message", preview("席1を吊ろう"))
        self.assertEqual(before, r.export())

    def test_first_question_without_reports_is_safe(self):
        r = Record(variant="B", seed=2201, human=1, requested="villager")
        for a in ({"type": "step"}, {"type": "speak", "text": "席2、誰が怪しい？"},
                  {"type": "step"}):
            r.act(a)
        answer = r.session.game.view().events[-1]
        self.assertEqual(answer.actor, 2)
        self.assertEqual(answer.dialogue.kind, K.ANSWER)
        self.assertIsNone(answer.nomination)
        self.assertIn("横並び", answer.text)


class QualityTests(unittest.TestCase):
    def test_excludes_runoffs_and_pairs_replies_by_speech_number(self):
        from examples.quality import measure

        def speech(actor, kind, to=None, number=None, target=None):
            return dict(type="speech", day=3, actor=actor, text="席2に入れたい。", claim=None,
                        nomination=target, dialogue=dict(kind=kind, to=to, target=target, reply_to=number))

        events = [
            speech(2, "ask", 1),
            speech(1, "answer", 2, 1, 2),
            speech(3, "ask", 2),
            speech(2, "answer", 3, 3),
            dict(type="ballot", day=3, round=1, votes=[[1, 3], [2, 1], [3, 2]], executed=None),
            dict(type="ballot", day=3, round=2, votes=[[1, 2], [2, 1], [3, 2]], executed=2),
        ]
        result = measure(dict(variant="B", human=None, outcome={"side": "village"}, roles=B,
                              events=events, review={"decisions": [
                                  dict(day=3, round=1, kind="vote", actor=1, target=3)]}))
        self.assertEqual((result["three"], result["runoffs"], result["changed"]), (1, 1, 1))
        self.assertEqual((result["specific"], result["asks"]), (1, 2))
