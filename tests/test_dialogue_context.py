"""Interactive Japanese, evidence from opinions and bounded public negotiation."""

from dataclasses import replace
import unittest

from momokuri import (
    Claim, Dialogue, DialogueKind as K, Game, Role, converse, infer, parse_dialogue, propose_dialogue,
)
from momokuri.dialogue import pending
from momokuri.perspective import perspective
from tests.test_dialogue import opening
from tests.test_game import C, F, execute, swap


def ordinary():
    g = Game("C", roles=C)
    g.resolve_night(divinations={4: 1})
    return g


class JapaneseTests(unittest.TestCase):
    def test_polite_requests_and_indirect_speech(self):
        view = opening().view(1)
        for text, expected in (
            ("＠３さん、誰が一番怪しいと思う？", Dialogue(K.ASK, 3)),
            ("席３は今誰に投票するの？", Dialogue(K.ASK, 3)),
            ("3番さん、5番をどう思いますか？", Dialogue(K.OPINION, 3, 5)),
            ("席3、席5の印象は？", Dialogue(K.OPINION, 3, 5)),
            ("席３、席５についてどう思う？", Dialogue(K.OPINION, 3, 5)),
            ("席3、席5に票を合わせてくれない？", Dialogue(K.VOTE, 3, 5)),
            ("席3、一緒に席5に投票しませんか？", Dialogue(K.VOTE, 3, 5)),
            ("席４、今夜は席５を占ってほしい", Dialogue(K.DIVINE, 4, 5)),
            ("＠６、今夜席４を護衛してもらえるかな？", Dialogue(K.GUARD, 6, 4)),
            ("席7、席0を蘇生していただけますか？", Dialogue(K.REVIVE, 7, 0)),
            ("私は席2を信じたい。", Dialogue(K.SUPPORT, target=2)),
            ("今のところ、席2が少し気になる。", Dialogue(K.SUSPECT, target=2)),
            ("個人的には席2は黒寄り", Dialogue(K.SUSPECT, target=2)),
            ("今日は席5に一票！", Dialogue(K.NOMINATE, target=5)),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_dialogue(view, text), expected)

    def test_no_accidental_orders_or_endorsements_in_free_chat(self):
        g = ordinary()
        converse(g, 5, "席3、席2に投票して")
        for text in ("席2は怪しい？", "席2が怪しいとは思わない", "席2を疑ってない",
                     "席2の判定を信じたくない", "席2を疑うかはまだ決めてない",
                     "席2は白くない", "席2が気になるという意見には反対", "席2に投票しない",
                     "席3、席2を占ってほしくない", "席3、席2を占ってくれない",
                     "「席2に投票する」とは言ってない", "席2が狐？", "賛成じゃない",
                     "席3と席2を占って", "席3、席2は怪しいと思う？", "席12を信じる"):
            with self.subTest(text=text):
                converse(g, 3, text)
                event = g.view().events[-1]
                self.assertEqual(event.text, text)
                self.assertIsNone(event.dialogue)
                self.assertIsNone(event.nomination)
                self.assertIsNone(event.trust)
        self.assertEqual(len(pending(g.view(3))), 1)

    def test_implicit_why_uses_only_the_last_public_suggestion(self):
        g = ordinary()
        self.assertIsNone(parse_dialogue(g.view(3), "なぜ？"))
        g.claim(4, Claim(Role.SEER, 1, 1, True))
        g.nominate(4, 1, "席1に投票する")
        self.assertIsNone(parse_dialogue(g.view(4), "なぜ？"))
        converse(g, 3, "どうして？")
        self.assertEqual(g.view().events[-1].dialogue, Dialogue(K.WHY, 4))
        answer = propose_dialogue(g.view(4))
        self.assertEqual(answer, Dialogue(K.ANSWER, 3, 1, 3))
        converse(g, 4, answer)
        self.assertIn("席1に●", g.view().events[-1].text)
        g.speak(6, "昼ごはんだよ。")
        self.assertIsNone(parse_dialogue(g.view(3), "なぜ？"))

    def test_follow_does_not_invent_or_revive_a_proposal(self):
        g = ordinary()
        with self.assertRaises(ValueError):
            converse(g, 3, "席4の提案に賛成")
        g.nominate(4, 1, "席1を推す")
        proposal = parse_dialogue(g.view(3), "席4の提案に賛成")
        self.assertEqual(proposal, Dialogue(K.FOLLOW, 4, 1))
        g.nominate(4, 2, "やっぱり席2")
        with self.assertRaises(ValueError):
            converse(g, 3, proposal)
        converse(g, 3, "席4の提案に賛成")
        self.assertEqual(g.view().events[-1].nomination, 2)
        self.assertIsNone(g.view().events[-1].trust)
        execute(g, 2)
        g.resolve_night(attack=5, guards={6: 4}, divinations={4: 3})
        with self.assertRaises(ValueError):
            converse(g, 3, "席4の提案に賛成")


class NegotiationTests(unittest.TestCase):
    def test_unreported_private_reading_does_not_escape_through_an_opinion(self):
        replies = []
        for roles in (F, swap(F, 1, 7)):
            g = Game("F", roles=roles)
            g.resolve_night(divinations={4: 1})
            converse(g, 3, "席4、席1をどう思う？")
            reply = propose_dialogue(g.view(4))
            converse(g, 4, reply)
            replies.append(g.view().events[-1])
            self.assertIsNone(replies[-1].nomination)
            self.assertIsNone(propose_dialogue(g.view(4)))
        self.assertEqual(*replies)

    def test_a_public_result_gives_a_reason_without_becoming_a_vote(self):
        for black, kind in ((True, K.SUSPECT), (False, K.SUPPORT)):
            g = ordinary()
            g.claim(4, Claim(Role.SEER, 1, 1, black))
            converse(g, 3, "席4、席1をどう思う？")
            reply = propose_dialogue(g.view(4))
            self.assertEqual(reply, Dialogue(kind, 3, 1, 2))
            with self.assertRaises(ValueError):
                converse(g, 4, replace(reply, target=2))
            converse(g, 4, reply)
            event = g.view().events[-1]
            self.assertIsNone(event.nomination)
            self.assertIn("●" if black else "○", event.text)
            with self.assertRaises(ValueError):
                converse(g, 4, reply)

    def test_incompatible_reply_and_counteroffers(self):
        g = ordinary()
        converse(g, 6, "席3、席1に投票して")
        converse(g, 4, "席3、席5を占って")
        for text in ("#1 反対、席1を吊ろう", "#1 反対、席3を吊ろう", "#2 反対、席6を吊ろう"):
            with self.assertRaises(ValueError):
                converse(g, 3, text)
        g.vote(3, 5)
        converse(g, 3, "#1 反対、席6を吊ろう")
        answer = g.view().events[-1]
        self.assertEqual(answer.dialogue, Dialogue(K.COUNTER, 6, 6, 1))
        self.assertEqual(answer.nomination, 6)
        self.assertEqual(g.view(3).own_vote, 5)
        self.assertEqual([n for n, _ in pending(g.view(3))], [2])

    def test_ai_counteroffer_cites_its_own_report(self):
        g = ordinary()
        g.claim(4, Claim(Role.SEER, 1, 1, True))
        g.nominate(4, 1, "席1に投票する")
        converse(g, 3, "席4、席5に投票してくれない？")
        msg = propose_dialogue(g.view(4))
        self.assertEqual(msg, Dialogue(K.COUNTER, 3, 1, 3))
        converse(g, 4, msg)
        answer = g.view().events[-1]
        self.assertEqual(answer.nomination, 1)
        self.assertIn("席1に●", answer.text)
        self.assertFalse(pending(g.view(3)))

    def test_divination_objection_explains_public_conflict_and_retraction_clears_it(self):
        g = opening()
        for seat in (4, 5):
            g.claim(seat, Claim(Role.SEER))
            converse(g, 3, f"席{seat}、席8を占ってくれる？")
            converse(g, seat, propose_dialogue(g.view(seat)))
        self.assertIn("ほかの人が占う予定", g.view().events[-1].text)
        g.claim(4, Claim(Role.SEER, retract=True))
        converse(g, 3, "席5、席8を占ってもらえる？")
        self.assertIs(propose_dialogue(g.view(5)).kind, K.AGREE)

    def test_public_stance_is_not_a_card_reading_or_duplicate_evidence(self):
        g = ordinary()
        before = perspective(g.view()).observer(3)
        worlds = infer(g.view()).wolf_pairs()
        converse(g, 3, "席1が少し気になる")
        wary = perspective(g.view()).observer(3)
        self.assertGreater(wary.votes[1], before.votes[1])
        converse(g, 3, "席1は狼っぽい")
        self.assertEqual(wary, perspective(g.view()).observer(3))
        converse(g, 3, "席1を信じたい")
        self.assertLess(perspective(g.view()).observer(3).votes[1], before.votes[1])
        self.assertIsNone(g.view().events[-1].trust)
        self.assertEqual(infer(g.view()).wolf_pairs(), worlds)
        g.claim(1, Claim(Role.SEER))
        converse(g, 3, "席1の発言を支持します")
        self.assertEqual(g.view().events[-1].trust, 1)
        self.assertIsNone(g.view().events[-1].nomination)
        self.assertIsNone(g.view(3).own_vote)

    def test_only_outside_speakers_can_tip_a_close_vote_request(self):
        g = ordinary()
        converse(g, 6, "席3、席1に投票して")
        converse(g, 6, "席1は黒っぽい")
        self.assertIs(propose_dialogue(g.view(3)).kind, K.DISSENT)
        converse(g, 8, "席1が少し気になる")
        self.assertIs(propose_dialogue(g.view(3)).kind, K.AGREE)
        converse(g, 8, "席1が少し気になる")
        converse(g, 7, "席1を信じたい")
        self.assertIs(propose_dialogue(g.view(3)).kind, K.DISSENT)
        converse(g, 8, "席1を信じる")
        self.assertIs(propose_dialogue(g.view(3)).kind, K.DISSENT)

    def test_defending_a_candidate_can_prompt_a_question_instead_of_a_vote_request(self):
        g = ordinary()
        g.nominate(3, 1, "席1を推すよ")
        self.assertIs(propose_dialogue(g.view(3), initiate=True).kind, K.VOTE)
        converse(g, 2, "席1は白寄り")
        poll = propose_dialogue(g.view(3), initiate=True)
        self.assertIs(poll.kind, K.OPINION)
        self.assertEqual(poll.target, 1)
        self.assertNotIn(poll.to, (1, 2, 3))
        converse(g, 3, poll)
        converse(g, poll.to, "#3 席1が少し気になる")
        self.assertIsNone(g.view().events[-1].nomination)
        self.assertFalse(pending(g.view(poll.to)))
