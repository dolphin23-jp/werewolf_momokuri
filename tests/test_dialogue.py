"""Interactive conversations through real day, ballot and night transitions."""

from dataclasses import replace
import unittest

from momokuri import Ability, Claim, Game, Role
from momokuri.dialogue import (
    Dialogue, DialogueKind as K, converse, parse_dialogue, pending, propose_dialogue, requested_target,
)
from tests.test_game import A, B, C, F, execute, swap


def opening():
    game = Game("A", roles=A)
    game.resolve_night(divinations={4: 1, 5: 2})
    return game


class DialogueTests(unittest.TestCase):
    def test_commands_and_unmatched_speech(self):
        g = opening()
        for text, expected in (
            ("＠３、誰を疑う？", Dialogue(K.ASK, 3)),
            ("席３さん、なぜ？", Dialogue(K.WHY, 3)),
            ("3番、5番に投票して", Dialogue(K.VOTE, 3, 5)),
            ("席3、席5を占って", Dialogue(K.DIVINE, 3, 5)),
            ("席3、席5を護衛して", Dialogue(K.GUARD, 3, 5)),
            ("席3、席5を蘇生して", Dialogue(K.REVIVE, 3, 5)),
            ("席5を吊ろう", Dialogue(K.NOMINATE, target=5)),
            ("席0は狐", Dialogue(K.FOX, target=0)),
            ("ＰＰ 席５", Dialogue(K.PP, target=5)),
            ("席3、pp 席5！", Dialogue(K.PP, 3, 5)),
            ("席15に投票して", None), ("「席3は狐」とは言ってない", None),
        ):
            self.assertEqual(parse_dialogue(g.view(1), text), expected, text)
        converse(g, 1, "『席3を吊ろう』には反対")
        self.assertIsNone(g.view().events[-1].dialogue)
        self.assertIsNone(g.view().events[-1].nomination)
        g.speak(1, "席3を吊ろう")
        self.assertIsNone(g.view().events[-1].dialogue)

    def test_speech_numbers_authorization_and_no_reply_loop(self):
        g = opening()
        g.speak(1, "おはよう")
        converse(g, 3, "席4、誰を疑う？")
        converse(g, 6, "席4、なぜ？")
        self.assertEqual([n for n, _ in pending(g.view(4))], [3, 2])
        answer = Dialogue(K.ANSWER, 3, 1, 2)
        before = g.view()
        for actor, msg in ((2, answer), (4, replace(answer, to=6)), (4, replace(answer, target=4)),
                           (4, replace(answer, reply_to=True)), (4, replace(answer, kind=K.AGREE)),
                           (4, "反対"), (4, Dialogue(K.ASK, 4)), (4, Dialogue(K.VOTE, 1, 1))):
            with self.assertRaises(ValueError):
                converse(g, actor, msg)
            self.assertEqual(g.view(), before)
        converse(g, 4, "#2 席1を疑う")
        self.assertEqual(g.view().events[-1].dialogue, answer)
        self.assertEqual(g.view().events[-1].nomination, 1)
        with self.assertRaises(ValueError):
            converse(g, 4, answer)
        converse(g, 4, "回答 前の発言が気になったよ")
        self.assertEqual(g.view().events[-1].dialogue, Dialogue(K.ANSWER, 6, None, 3))
        self.assertIsNone(g.view().events[-1].nomination)
        for seat in g.alive:
            self.assertIsNone(propose_dialogue(g.view(seat)))

    def test_sharing_a_suspicion_does_not_imply_a_vote(self):
        # No known fox competing with the request. The conflicting case
        # is exercised for both versions in test_relationships.
        g = Game("A", roles=swap(A, 0, 8))
        g.resolve_night(divinations={4: 1, 5: 2})
        g.nominate(3, 1, "席1かな")
        converse(g, 6, "席3、席1に投票して")
        msg = propose_dialogue(g.view(3))
        self.assertEqual(msg, Dialogue(K.AGREE, 6, 1, 2))
        g.vote(3, 2)
        g.vote(6, 9)
        self.assertEqual(propose_dialogue(g.view(3)), msg)
        converse(g, 3, msg)
        self.assertEqual(g.view(3).own_vote, 2)
        self.assertIsNone(g.view().own_vote)
        self.assertEqual(g.view().events[-1].nomination, 1)
        converse(g, 8, "席3、席2に投票して")
        reply = propose_dialogue(g.view(3))
        self.assertIs(reply.kind, K.DISSENT)
        converse(g, 3, reply)
        self.assertIsNone(g.view().events[-1].nomination)
        converse(g, 1, "席3、なぜ？")
        converse(g, 3, propose_dialogue(g.view(3)))
        self.assertEqual(g.view().events[-1].nomination, 1)

    def test_undeclared_seats_refuse_even_when_holding_the_card(self):
        g = opening()
        for seat in (3, 4):
            converse(g, 2, f"席{seat}、席1を占って")
            response = propose_dialogue(g.view(seat))
            self.assertIs(response.kind, K.REFUSE)
            converse(g, seat, response)
        self.assertEqual(g.view().events[-1].text, g.view().events[-3].text)
        self.assertFalse(pending(g.view()))
        self.assertIsNone(propose_dialogue(g.view(), initiate=True))

    def test_diviners_can_split_and_do_not_receive_unaccepted_orders(self):
        g = opening()
        for seat in (4, 5):
            g.claim(seat, Claim(Role.SEER, 1, seat - 3, True))
            converse(g, 3, f"席{seat}、席8を占って")
            answer = propose_dialogue(g.view(seat))
            self.assertIs(answer.kind, K.AGREE if seat == 4 else K.DISSENT)
            converse(g, seat, answer)
        self.assertIsNone(requested_target(g.view(4), Ability.DIVINE))
        execute(g, 9)
        self.assertEqual(requested_target(g.view(4), Ability.DIVINE), 8)
        self.assertIsNone(requested_target(g.view(5), Ability.DIVINE))
        self.assertIsNone(requested_target(g.view(4), Ability.GUARD))
        g.resolve_night(attack=3, divinations={4: 8, 5: 3}, guards={6: 8})
        execute(g, 7)
        self.assertIsNone(requested_target(g.view(4), Ability.DIVINE))

    def test_guard_target_must_survive_and_reply_cannot_cross_days(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 1})
        converse(g, 3, "席6、席7を護衛して")
        converse(g, 6, "賛成")
        converse(g, 3, "席5、なぜ？")
        reply = propose_dialogue(g.view(5))
        execute(g, 7)
        self.assertIsNone(requested_target(g.view(6), Ability.GUARD))
        with self.assertRaises(ValueError):
            converse(g, 5, reply)
        g.resolve_night(attack=3, divinations={4: 2}, guards={6: 4})
        with self.assertRaises(ValueError):
            converse(g, 5, reply)
        self.assertIsNone(propose_dialogue(g.view(3), initiate=True))

    def test_only_from_third_night_can_a_magician_be_asked_to_revive(self):
        g = Game("C", roles=C)
        g.resolve_night(divinations={4: 1})
        with self.assertRaises(ValueError):
            converse(g, 3, "席7、席0を蘇生して")
        execute(g, 2)
        g.resolve_night(attack=9, divinations={4: 3}, guards={6: 4})
        with self.assertRaises(ValueError):
            converse(g, 3, "席7、席1を蘇生して")
        converse(g, 3, "席7、席0を蘇生して")
        converse(g, 7, "賛成")
        self.assertIsNone(g.view().events[-1].nomination)
        execute(g, 3)
        self.assertEqual(requested_target(g.view(7), Ability.REVIVE), 0)

    def test_automatic_openings_stop_and_do_not_leak_a_private_action(self):
        g = opening()
        g.claim(4, Claim(Role.SEER, 1, 1, True))
        for _ in range(5):
            msg = next(((i, m) for i in sorted(g.alive)
                        if (m := propose_dialogue(g.view(i), initiate=True))), None)
            if msg is None:
                break
            converse(g, *msg)
        self.assertIsNone(msg)
        self.assertLess(g.minutes, 720)
        self.assertEqual(len([e for e in g.view().events if getattr(e, "dialogue", None)]), 4)
        self.assertIsNone(g.view().own_vote)

    def test_last_three_wolf_can_ask_a_claimed_madman_for_pp(self):
        g = Game("B", roles=swap(B, 0, 3))
        g.resolve_night(divinations={4: 1})
        for victim, attack in ((2, 7), (4, 8), (5, 9)):
            execute(g, victim)
            g.resolve_night(attack=attack, divinations={4: 1} if 4 in g.alive else {})
        g.claim(6, Claim(Role.MADMAN))
        msg = propose_dialogue(g.view(1), initiate=True)
        self.assertEqual(msg, Dialogue(K.PP, 6, 3))
        converse(g, 1, msg)
        self.assertEqual(g.view().events[-1].nomination, 3)
        self.assertEqual(g.view().known_roles, ())

    def test_suspected_surviving_fox_can_be_named_without_a_role_claim(self):
        g = opening()
        for victim, attack in ((7, 8), (1, 9)):
            execute(g, victim)
            g.resolve_night(attack=attack, divinations={4: 2, 5: 3}, guards={6: 4})
        msg = propose_dialogue(g.view(4), initiate=True)
        self.assertEqual(msg, Dialogue(K.FOX, target=0))
        converse(g, 4, msg)
        speech = g.view().events[-1]
        self.assertIsNone(speech.claim)
        self.assertEqual(speech.nomination, 0)
