import json
import unittest

from momokuri import DialogueKind as K, Game, Role, Evidence, converse, decide, parse_dialogue, propose_dialogue
from momokuri.record import Record, OLD
from momokuri.social import STYLES
from tests.test_game import F, execute
from tests.test_perspective import debate


def coalition_targets(view, evidence=()):
    return {a.target for a in decide(view, samples=1, evidence=evidence).adjustments if a.code == "coalition"}


class SocialTests(unittest.TestCase):
    def test_partner_and_spy_can_follow_public_countervote(self):
        g = debate("F")
        for actor in (1, 9):
            self.assertEqual(coalition_targets(g.view(actor)), {7})
        g.vote(2, 8)
        self.assertEqual(coalition_targets(g.view(9)), {7})

    def test_madman_uses_own_belief_not_actual_wolves(self):
        view = debate().view(6)
        self.assertEqual(len(view.known_roles), 1)
        favored = (Evidence("test", {2: Role.WOLF}, 30),)
        self.assertIn(7, coalition_targets(view, favored))
        disfavored = (Evidence("test", {2: Role.VILLAGER}, 30),)
        self.assertNotIn(7, coalition_targets(view, disfavored))

    def test_runoff_uses_open_ballot(self):
        g = debate("F")
        for voter, target in enumerate([8,8,8,1,1,1,2,4,4], 1):
            g.vote(voter, target)
        self.assertEqual(g.round, 2)
        self.assertEqual(coalition_targets(g.view(9)), {8})

    def test_spy_dialogue_does_not_reveal_allies(self):
        g = debate("F")
        converse(g, 2, "席9、席7に投票して")
        message = propose_dialogue(g.view(9))
        self.assertIs(message.kind, K.AGREE)
        converse(g, 9, message)
        self.assertNotIn("仲間", g.view().events[-1].text)
        self.assertEqual(g.view().events[-1].nomination, 7)

    def test_ten_styles_are_not_changes_to_probabilities(self):
        self.assertEqual(len(set(STYLES)), 10)
        view = debate("F").view(3)
        notes = [a for a in decide(view, samples=1).adjustments if a.code == "style"]
        self.assertTrue(notes)
        self.assertTrue(all(abs(a.delta) <= .12 for a in notes))

    def test_ballot_reply_does_not_nominate_again(self):
        g = Game("F", roles=F)
        g.resolve_night(divinations={4: 1})
        g.nominate(3, 7, "席7に入れたい。")
        execute(g, 8)
        g.resolve_night(attack=5, divinations={4: 2}, guards={6: 4, 7: 4})
        converse(g, 4, "席3、昨日なぜ席8に入れたの？")
        converse(g, 3, propose_dialogue(g.view(3)))
        e = g.view().events[-1]
        self.assertIsNone(e.nomination)
        self.assertIn("席8", e.text)
        self.assertIn("席7", e.text)
        converse(g, 4, "席3、昨日なぜ席1に投票したの？")
        converse(g, 3, propose_dialogue(g.view(3)))
        self.assertIn("入れていない", g.view().events[-1].text)

    def test_ambiguous_or_negative_statements_are_not_votes(self):
        g = debate("F")
        view = g.view(5)
        for text in ("私もその人に入れる？", "席7の誘導が怪しいとは思わない", "席2の投票先は怪しい？",
                     "『私もその人に入れる』", "席2を黒で見ていない"):
            self.assertIsNone(parse_dialogue(view,text))
        for text, kind in (("私もその人に入れる", K.FOLLOW), ("根拠は？", K.WHY),
                           ("席7の票替えが不自然", K.SUSPECT), ("席2を村目で見てる", K.SUPPORT),
                           ("席7の誘導が怪しいからそこに投票する", K.NOMINATE)):
            self.assertIs(parse_dialogue(view, text).kind, kind)
        g.speak(4,"ちょっと待って")
        self.assertIsNone(parse_dialogue(g.view(5),"その提案に賛成"))

    def test_saved_engine_is_scoped_to_one_record(self):
        for version in (OLD, None, OLD):
            rec = Record(variant="B", seed=5, human=1, requested="villager", samples=1,
                         **({"version":version} if version else {}))
            rec.act({"type":"step"})
            rec.act({"type":"speak","text":"席3の誘導が怪しい"})
            restored=Record.restore(json.loads(json.dumps(rec.export())))
            self.assertEqual(restored.export(),rec.export())
            self.assertEqual(restored.session.game.view().events[-1].dialogue is None, bool(version))


class ComparisonTests(unittest.TestCase):
    def test_matched_ballots_do_not_count_runoffs_or_missing_helpers(self):
        from examples.coordination import opening
        ballot = {"day": 2, "round": 1, "votes": [[1, 3], [2, 3], [9, 1]]}
        second = {"day": 2, "round": 2, "votes": [[1, 2], [2, 3], [9, 3]]}
        row = {"roles": F, "ballots": [ballot, second]}
        self.assertEqual(opening(row), {"wolves_together": True, "wolf_on_wolf": False,
                                        "spy_with_pack": False, "spy_on_wolf": True})
        ballot["votes"].pop()
        self.assertNotIn("spy_on_wolf", opening(row))
