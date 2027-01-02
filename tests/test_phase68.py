"""Paired decisions and chronology for public hypotheses about bluffs."""
from dataclasses import replace
import unittest

from examples.motivation_trial import compare, morning
from examples.persuasion_trial import checkpoint, fork
from momokuri import Role as R
from momokuri._forecast import Signals
from momokuri.events import Argument, Ballot, Claim, Dialogue, DialogueKind as K, Speech
from momokuri.motivation import history, read, interest, review
from momokuri.perspective import perspective
from momokuri.record import PHASE64, Record


def pledge(day=2, t=4):
    return Speech(day, 1, f"席{t}に投票する", 15, nomination=t)


def opinion(t, kind=K.SUPPORT):
    return Speech(2, 1, "意見", 15, dialogue=Dialogue(kind, target=t))


# As cast, #3 leads 3-2. Moving the first vote to #4 would reverse the execution.
FIRST = Ballot(2, 1, ((1, 3), (2, 3), (3, 4), (4, 3), (5, 4)), 3)


class MotiveTests(unittest.TestCase):
    def test_different_explanations_same_vote(self):
        report = Speech(2, 5, "●", 15, claim=Claim(R.SEER, 1, 3, True))
        shield = read((pledge(), FIRST, pledge(3)), 3, 1)
        changed = read((pledge(), report, FIRST, pledge(3)), 3, 1)
        self.assertTrue(shield.uncertain)
        self.assertIn("単独最多", shield.fact)
        self.assertFalse(changed.uncertain)
        self.assertTrue(read((report, pledge(), FIRST, pledge(3)), 3, 1).uncertain)
        self.assertTrue(read((pledge(), FIRST, report, pledge(3)), 3, 1).uncertain)

    def test_runoff_weakens_cover_story(self):
        tied = Ballot(2, 1, ((1, 3), (2, 3), (3, 4), (5, 4)), None)
        runoff = Ballot(2, 2, ((1, 4), (2, 3), (3, 4), (5, 4)), 4)
        events = (pledge(), tied, runoff, pledge(3, 2))
        self.assertFalse(read(events, 3, 1).uncertain)
        self.assertIsNone(interest(events, 3, 1, Argument("pressure", 2, 4)))

    def test_no_imagined_promise(self):
        withdrawal = Speech(2, 1, "撤回", 15, dialogue=Dialogue(K.WITHDRAW))
        for event in [opinion(4, K.SUSPECT), replace(pledge(), text="気になる"),
                      Speech(2, 1, "依頼", 15, dialogue=Dialogue(K.VOTE, 2, 4))]:
            self.assertFalse(list(history((event, FIRST), 3, 1)))
        self.assertFalse(list(history((pledge(), withdrawal, FIRST), 3, 1)))

    def test_latest_opinion_and_retracted_source(self):
        white = Speech(2, 5, "○", 15, claim=Claim(R.SEER, 1, 4, False))
        events = (white, pledge(), opinion(5))
        self.assertTrue(read(events, 2, 1).uncertain)
        self.assertIsNone(read(events + (opinion(5, K.SUSPECT),), 2, 1))
        back = replace(white, claim=Claim(R.SEER, retract=True))
        self.assertIsNone(read(events + (back, white), 2, 1))
        self.assertIsNone(read((pledge(), opinion(5), white), 2, 1))

    def test_repeat_is_not_corroboration(self):
        events = (pledge(), FIRST, pledge(3))
        self.assertEqual(read(events, 3, 1).reliance, read(events+(pledge(3),), 3, 1).reliance)

    def test_interest_identifies_beneficiary(self):
        a = Argument("preserve", 6, 4)
        self.assertEqual(interest((pledge(), FIRST), 3, 1, a).kind, "再び同じ人を残す")
        self.assertIsNone(interest((pledge(), FIRST), 3, 1, replace(a, alternative=5)))
        self.assertEqual(interest((), 3, 4, a).kind, "自己防衛")

    def test_public_scenarios_ignore_sealed_vote_and_card(self):
        r = morning()
        r.act(dict(type="speak", text="席4に投票する"))
        v = r.session._ai_view(2)
        f = r._run(perspective, v)
        self.assertEqual(f, r._run(perspective, replace(r.session._ai_view(4), own_vote=7)))
        other = r._run(perspective, v, literal=True)
        self.assertLess(f.observer(1).votes[4], other.observer(1).votes[4])
        for row in f.observers:
            self.assertAlmostEqual(sum(row.votes), 1.)
            self.assertEqual(row.votes[row.seat], 0.)
        self.assertEqual(f, r._run(perspective, v))

    def test_clarify_or_withdraw(self):
        r = checkpoint("C", 5, samples=1)
        x = fork(r, text="席2を信じたい")
        s = x.session
        self.assertIn("宣言を変える", s.game.view().events[-1].text)
        self.assertEqual(x._run(s.state)["clarify"], 2)
        self.assertIsNone(x._run(s.state)["review"])
        self.assertEqual(len(s._forecasts), 1)
        for msg, t in [("投票宣言を撤回する", None), ("席2に投票する", 2)]:
            y = fork(x, text=msg)
            v = y.session._ai_view(3)
            signals = y._run(Signals.from_view, v)
            self.assertEqual(signals.nominations[1], t)
            self.assertEqual(len(y.session._forecasts), 1)
            self.assertEqual(Record.restore(y.export()).export(), y.export())
        self.assertIsNone(fork(r, text="席2が少し気になる").session._probe)

    def test_interest_objection_requires_independent_reason(self):
        r = fork(checkpoint("C", 5, samples=1), text="席7を信じたい")
        x = fork(r, concern="motive", source=2)
        objection, reply = x.session.game.view().events[-2:]
        self.assertIn("自分が助かる", objection.text)
        self.assertEqual(reply.argument.kind, "concede")

    def test_review_never_labels_a_lie(self):
        p = dict(day=2, speaker=1, question=2, target=4)
        result, = review((pledge(), FIRST), [p])
        self.assertNotIn("actual", p)
        self.assertEqual(result["actual"], 3)
        self.assertEqual(result["reply"], "宣言の更新なし")

    def test_ablation_and_legacy_policy(self):
        r = fork(morning(), text="席4に投票する")
        self.assertIn("単独最多", r.session.game.view().events[-1].text)
        r.act(dict(type="speak", text="席4に投票する"))
        for _ in range(4):
            r.act(dict(type="step"))
        r.act(dict(type="end_day"))
        rows = compare(r)
        self.assertTrue(any(a != b for i,a,b,*_ in rows))
        view = r.session._ai_view(7)
        old = Record(variant="B", seed=4, human=1, version=PHASE64)
        self.assertEqual(old._run(Signals.from_view, view).reliance[1], 1.)
        self.assertLess(r._run(Signals.from_view, view).reliance[1], 1.)
        self.assertEqual(old._run(perspective, view), r._run(perspective, view, literal=True))

    def test_vote_split_is_questioned_but_not_an_automatic_veto(self):
        r = checkpoint("C", 5, samples=1)
        no = fork(r, text="席3、席5に投票して").session.game.view().events[-1]
        yes = fork(r, text="席3、席4に投票して").session.game.view().events[-1]
        self.assertEqual(no.dialogue.kind, K.DISSENT)
        self.assertIn("票が割れる", no.text)
        self.assertEqual(yes.dialogue.kind, K.AGREE)

    def test_progress_proposal_is_an_alternative_not_a_pledge(self):
        events = (pledge(), Speech(2, 1, "比較", 15, argument=Argument("verify", 3, 4)))
        r = read(events, 2, 1)
        self.assertEqual((r.declared, r.alternative), (4, 3))
        self.assertIsNone(read(events + (Speech(2, 1, "撤回", 15,
                          argument=Argument("concede", 3, 4, reply_to=2)),), 2, 1))
