import re
import unittest
from dataclasses import replace

from momokuri import Claim, Game, Role, Speech
from momokuri.claims import NAMES, render
from momokuri.dialogue import converse
from momokuri.events import Dialogue, DialogueKind as K, Whisper
from momokuri.session import public_log
from momokuri.voices import voice
from tests.test_game import B, swap


def speech(actor, kind, text, **kwargs):
    return Speech(3, actor, text, 30, dialogue=Dialogue(kind, **kwargs))


class VoiceTests(unittest.TestCase):
    def test_ten_identities_and_repeat_variation(self):
        questions = [speech(i, K.ASK, f"席{(i + 1) % 10}、誰を疑ってる？", to=(i + 1) % 10)
                     for i in range(10)]
        self.assertEqual(len({voice(q).split("、", 1)[1] for q in questions}), 10)
        for q in questions:
            self.assertEqual(voice(q), voice(q, [Whisper(2, 5, "狼の作戦")]))
            self.assertNotEqual(voice(q), voice(q, [q]))

    def test_why_uses_only_latest_same_day_public_proposal(self):
        prior = Speech(3, 1, "誤誘導の自由文には席9と書いた。", 30, nomination=0)
        question = speech(4, K.WHY, "席1、その理由を聞かせて？", to=1)
        self.assertIn("席0", voice(question, [prior]))
        self.assertNotIn("席9", voice(question, [prior]))
        self.assertNotIn("席0", voice(question, [replace(prior, day=2)]))
        self.assertNotIn("席0", voice(question, [prior, replace(prior, nomination=None)]))

    def test_reports_keep_exact_role_night_target_and_color(self):
        for actor in range(10):
            target = (actor + 1) % 10
            for role, color, word in ((Role.SEER, True, "●"), (Role.MEDIUM, False, "○"),
                                      (Role.HUNTER, None, "護衛"), (Role.MAGICIAN, None, "蘇生を試み")):
                claim = Claim(role, 3, target, color)
                event = Speech(4, actor, render(claim), 30, claim=claim)
                for history in ([], [event]):
                    shown = voice(event, history)
                    for token in (NAMES[role] + "CO", "3日目", f"席{target}", word):
                        self.assertIn(token, shown)
                    self.assertNotIn("成功", shown)
                self.assertIn("撤回", voice(replace(event, claim=Claim(role, retract=True))))

    def test_questions_keep_provisional_opinions_and_counterproposal(self):
        for actor in range(10):
            for kind, body, tokens in (
                (K.SUSPECT, "席3のことは少し疑ってる。", ("少し", "疑")),
                (K.SUPPORT, "席3の話はひとまず信じているよ。", ("ひとまず", "信じ")),
                (K.DISSENT, "その案には反対だよ。今日は席3を推しているから。", ("反対", "推し")),
                (K.COUNTER, "その案には反対。代わりに席3を吊りたい。", ("反対", "吊")),
                (K.AGREE, "賛成。今夜は席3を護衛するよ。", ("賛成", "護衛")),
            ):
                event = speech(actor, kind, "席1、" + body, to=1, target=3, reply_to=1)
                text = voice(event)
                self.assertEqual(re.findall(r"席\d", text), ["席1", "席3"])
                for token in tokens:
                    self.assertIn(token, text)

    def test_projection_preserves_human_text_clock_citations_and_prior_lines(self):
        game = Game("B", roles=swap(B, 0, 3))
        game.resolve_night(divinations={4: 2})
        game.claim(4, Claim(Role.SEER, 1, 2, True))
        converse(game, 1, "席4、誰を疑う？")
        converse(game, 4, Dialogue(K.ANSWER, to=1, target=2, reply_to=2))
        view = game.view()
        human = public_log(view.events, 1)
        self.assertEqual(human[-2]["text"], "席4、誰を疑う？")
        self.assertNotEqual(human[-1]["text"], view.events[-1].text)
        self.assertEqual(human[-1]["dialogue"]["reply_to"], 2)
        self.assertEqual(human[-1]["nomination"], 2)
        self.assertEqual(human[-1]["minutes"], view.events[-1].minutes)
        self.assertEqual(view, game.view())
        game.speak(3, "なるほど。")
        self.assertEqual(public_log(game.view().events, 1)[:-1], human)

    def test_same_claim_sounds_identical_for_bluff_and_truth(self):
        lines = []
        for roles in (B, swap(B, 4, 6)):
            g = Game("B", roles=roles)
            g.resolve_night(divinations={roles.index(Role.SEER): 2})
            g.claim(4, Claim(Role.SEER, 1, 2, True))
            lines.append(public_log(g.view().events, None)[-1])
        self.assertEqual(*lines)

    def test_proposal_and_conditional_fox_risk_stay_distinct(self):
        for i in range(10):
            proposal = Speech(4, i, "席6が最後の狼かも。今日は残して、狐候補の席0を吊りたい。",
                              30, nomination=0)
            shown = voice(proposal)
            self.assertIn("席6が最後の狼かも", shown)
            self.assertIn("残して、狐候補の席0を吊", shown)
            self.assertNotIn("投票した。", shown)

    def test_agreed_order_does_not_change_with_wording(self):
        agreement = speech(8, K.AGREE, "席3、賛成。今夜は席0を蘇生してみるよ。", to=3, target=0, reply_to=1)
        first = voice(agreement)
        repeat = voice(agreement, [agreement])
        self.assertNotEqual(first, repeat)
        for line in (first, repeat):
            self.assertIn("賛成", line)
            self.assertIn("今夜は席0の蘇生を試みます", line)
