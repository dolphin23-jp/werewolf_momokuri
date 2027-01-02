"""Whole-utterance Japanese patterns for the interactive input box."""

import re
from unicodedata import normalize

from ._exchange import POWERS, latest_proposal, latest_reply, pending
from .events import Dialogue, DialogueKind as K, View
from .rebuttal import speeches
from .version import coordinated, audited, legacy, modern

_SEAT = r"(?:席|@)?([0-9])(?:番)?(?:さん|くん|ちゃん)?"
_ADDRESS = _SEAT + r"(?:[、,:]|(?![0-9]))"
_PREFACE = r"(?:(?:私は|自分は|個人的には|今は|今日は|今のところ)[、,]?){0,2}"
_RESPONSES = {
    "賛成": K.AGREE, "賛成です": K.AGREE, "同意": K.AGREE, "同意します": K.AGREE,
    "了解": K.AGREE, "了解です": K.AGREE, "その案に乗る": K.AGREE,
    "反対": K.DISSENT, "反対です": K.DISSENT, "その案には反対": K.DISSENT,
    "回答拒否": K.REFUSE, "答えない": K.REFUSE, "今は答えられない": K.REFUSE,
    "保留": K.REFUSE, "保留します": K.REFUSE,
}
_WHY = r"(?:なぜ|どうして|なんで|理由は|理由を教えて|その理由を聞かせて)(?:くれる|ください|ほしい|ですか)?"
_ASK = (r"(?:は|、)?(?:今日|今)?(?:一番)?(?:誰を疑う|誰を疑ってる|誰を疑っている|誰が怪しい|"
        r"誰が一番怪しい|誰に投票する|誰を吊りたい|どこに投票する)(?:と思う|の|のかな|んですか|ですか)?")
_VOTE = r"(?:を吊ろう|を吊りたい|に投票する|に投票します|に入れる|に入れます|に一票)"
_REQUEST = (r"(?:ください|下さい|ほしい|欲しい|くれる|くれるかな|くれますか|もらえる|もらえるかな|"
            r"もらえますか|いただけますか|もらいたい|ほしいです)?")
_SUSPECT = (r"(?:が|は|のことが)(?:ちょっと|少し|かなり)?(?:気になる|気になります|気になってる|"
            r"怪しい気がする|怪しいと思う|怪しいと思います|怪しい|人?狼っぽい|黒い|黒っぽい|黒寄り)")
_SUPPORT = (r"(?:(?:を|のことを)(?:信じる|信じたい|信じてる|信じている|信用してる|信用する)|"
            r"の(?:発言|判定|占い結果|話)を(?:支持する|支持します|信じる|信じたい|信じてる)|"
            r"(?:は|が)(?:白い|白っぽい|白寄り|村っぽい|信用できる|真だと思う))")


def _request(line, question):
    # Keep the negative form of a request only as a direct polite question.
    suffix = _REQUEST if not question else "(?:" + _REQUEST + "|くれない|もらえない|くれませんか|もらえませんか)"
    for kind, (_, verb) in POWERS.items():
        if m := re.fullmatch(_ADDRESS + r"(?:(?:今夜|今晩)は?)?" + _SEAT + "を" + verb + suffix, line):
            return Dialogue(kind, int(m[1]), int(m[2]))
    if m := re.fullmatch(_ADDRESS + r"(?:今日|今日は)?(?:一緒に)?" + _SEAT +
                         r"(?:に投票して|に入れて|を吊って|に票を合わせて)" + suffix, line):
        return Dialogue(K.VOTE, int(m[1]), int(m[2]))
    if m := re.fullmatch(_ADDRESS + r"(?:一緒に)?" + _SEAT +
                         r"(?:に投票しよう|に投票しませんか|を吊ろう|に票を合わせよう)", line):
        return Dialogue(K.VOTE, int(m[1]), int(m[2]))


def _statement(view, line, number):
    if coordinated.get() and number is None and re.fullmatch(
            _PREFACE + r"投票宣言を撤回(?:する|します)?", line):
        return Dialogue(K.WITHDRAW)
    if line in _RESPONSES:
        return latest_reply(view, _RESPONSES[line], number=number)
    if m := re.fullmatch(r"(?:反対|反対です|それなら|代わりに)[、,。:]?" + _SEAT + _VOTE, line):
        return latest_reply(view, K.COUNTER, int(m[1]), number)
    if m := re.fullmatch(_PREFACE + _SEAT + r"(?:を疑う|を疑ってる|が怪しい)", line):
        subject = int(m[1])
        for n, e in pending(view):
            if number is not None and number != n:
                continue
            if e.dialogue.kind is K.OPINION and e.dialogue.target == subject:
                return latest_reply(view, K.SUSPECT, subject, n)
            if e.dialogue.kind in (K.ASK, K.WHY):
                return latest_reply(view, K.ANSWER, subject, n)
        if number is None:
            return Dialogue(K.SUSPECT if modern.get() else K.NOMINATE, target=subject)
        raise ValueError("質問の対象を確認してください。")
    for kind, phrase in ((K.SUPPORT, _SUPPORT), (K.SUSPECT, _SUSPECT)):
        if m := re.fullmatch(_PREFACE + _SEAT + phrase, line):
            subject = int(m[1])
            if number is not None or any(e.dialogue.kind is K.OPINION and e.dialogue.target == subject
                                         for _, e in pending(view)):
                return latest_reply(view, kind, subject, number)
            return Dialogue(kind, target=subject)
    if number is not None:
        return None
    if m := re.fullmatch(_PREFACE + _SEAT + r"の提案に(?:賛成|賛成です|乗る|同意)", line):
        actor = int(m[1])
        target = latest_proposal(view, actor)
        if target is None:
            raise ValueError("その人は今日まだ吊り候補を提案していません。")
        return Dialogue(K.FOLLOW, actor, target)
    if audited.get() and (m := re.fullmatch(_PREFACE + _SEAT + r"に投票したい(?:です)?", line)):
        return Dialogue(K.NOMINATE, target=int(m[1]))
    if m := re.fullmatch(_PREFACE + _SEAT + _VOTE, line):
        return Dialogue(K.NOMINATE, target=int(m[1]))
    if m := re.fullmatch(_PREFACE + _SEAT + r"(?:は狐|が狐|は妖狐|は狐だと思う)", line):
        return Dialogue(K.FOX, target=int(m[1]))
    if m := re.fullmatch("(?:" + _ADDRESS + r")?(?i:pp)[:、]?" + _SEAT, line):
        return Dialogue(K.PP, int(m[1]) if m[1] else None, int(m[2]))
    return None


def parse_dialogue(view: View, text: str) -> Dialogue | None:
    """Resolve only unambiguous references, never a fragment of a longer opinion."""
    if not isinstance(text, str):
        raise ValueError("発言を入力してください。")
    value = normalize("NFKC", text).strip()
    compact = re.sub(r"\s+", "", value)
    line = compact.rstrip("。?!")
    question = "?" in compact[len(line):]
    match = re.fullmatch(r"(?:#([0-9]{1,3}))?(.*)", line)
    number = int(match[1]) if match[1] else None
    body = match[2]
    if re.fullmatch(r"(?:#[0-9]{1,3}\s*)?回答[\s:、]+\S.*", value, re.S):
        return latest_reply(view, K.ANSWER, number=number)
    if number is None:
        if modern.get() and (message := _conversational(body, question)):
            return message
        if not legacy.get() and (extra := _context(view, body, question)):
            return extra
        if m := re.fullmatch(_ADDRESS + _ASK, body):
            return Dialogue(K.ASK, int(m[1]))
        if m := re.fullmatch(_ADDRESS + _WHY, body):
            return Dialogue(K.WHY, int(m[1]))
        if re.fullmatch(_WHY, body):
            today = speeches(view.events, view.day)
            if today and today[-1].actor != view.seat and today[-1].nomination is not None:
                return Dialogue(K.WHY, today[-1].actor)
            return None
        if m := re.fullmatch(_ADDRESS + _SEAT +
                             r"(?:(?:を|のことを?|について)どう思(?:う|いますか)|はどう見てる|をどう見てる|の印象は)"
                             r"(?:の|のかな|んですか)?", body):
            return Dialogue(K.OPINION, int(m[1]), int(m[2]))
        request = _request(body, question)
        if request is not None:
            return request
    return None if question else _statement(view, body, number)


def _context(view, line, question):
    """Only resolve a pronoun when a single public proposal supplies its referent."""
    today = speeches(view.events, view.day)
    last = today[-1] if today else None
    if m := re.fullmatch(_ADDRESS + r"(?:昨日の)?(?:投票理由は|投票先を教えて|票を変えた理由は|どうして票を変えたの|昨日は誰に入れたの)", line):
        return Dialogue(K.BALLOT, int(m[1]))
    if m := re.fullmatch(_ADDRESS + r"昨日(?:は)?(?:なぜ|どうして)" + _SEAT + r"に(?:投票した|入れた)(?:の|んですか)?", line):
        return Dialogue(K.BALLOT, int(m[1]), int(m[2]))
    if m := re.fullmatch(_ADDRESS + r"(?:今のところ|結局|率直に)?(?:一番黒いのは誰|吊り候補は誰|誰を吊るつもり|誰に入れる予定|誰が狼だと思う)", line):
        return Dialogue(K.ASK, int(m[1]))
    if m := re.fullmatch(_ADDRESS + _SEAT + r"(?:って|は)(?:村目|狼目|白だと思う|黒だと思う|どう見える|どう思ってる)", line):
        return Dialogue(K.OPINION, int(m[1]), int(m[2]))
    if last and last.actor != view.seat and last.nomination is not None:
        if line in ("その人を疑う理由は", "どうしてその人", "根拠は", "どこが怪しいの"):
            return Dialogue(K.WHY, last.actor)
        if not question and line in ("私もその人に入れる", "その提案に賛成", "私も同じ人に投票する"):
            return Dialogue(K.FOLLOW, last.actor, last.nomination)
        if m := re.fullmatch(_ADDRESS + r"その人(?:をどう思う|はどう見てる)", line):
            return Dialogue(K.OPINION, int(m[1]), last.nomination)
    if question:
        return None
    if m := re.fullmatch(_PREFACE + _SEAT + r"(?:の)?(?:票替え|投票先|昨日の発言|誘導|かばい方|庇い方)(?:が|は)(?:不自然|引っかかる|怪しい|気になる|おかしい)", line):
        return Dialogue(K.SUSPECT, target=int(m[1]))
    if m := re.fullmatch(_PREFACE + _SEAT + r"(?:は|を)(?:村目で見てる|村目で見ています|白で見てる|信用したい|残したい)", line):
        return Dialogue(K.SUPPORT, target=int(m[1]))
    if m := re.fullmatch(_PREFACE + _SEAT + r"(?:は|を)(?:狼目で見てる|黒で見てる|狼だと思う|黒だと思う)", line):
        return Dialogue(K.SUSPECT, target=int(m[1]))
    if m := re.fullmatch(_SEAT + r"(?:の)?(?:票替え|誘導|投票先)が(?:怪しい|気になる|不自然)(?:から|ので)[、,]?(?:今日は)?(?:この人|そこ|この席)?" + _VOTE, line):
        return Dialogue(K.NOMINATE, target=int(m[1]))


def _conversational(line, question):
    """Whole sentences only. No partial matches inside a denial or quotation."""
    if m := re.fullmatch(_ADDRESS + r"(?:は|、)?(?:今|今日|今日は|今のところ)?(?:一番|いちばん)?"
                         r"(?:怪しいのは誰|怪しい人は誰|狼っぽいのは誰|どこを?吊りたい|誰吊りたい|"
                         r"どこに入れる|誰に入れる|誰を吊る|吊るなら誰|誰が怪しそう)(?:なの|ですか|の|かな)?", line):
        return Dialogue(K.ASK, int(m[1]))
    if m := re.fullmatch(_ADDRESS + _SEAT + r"(?:って|は|のこと)(?:どう見てる|どう思う|どう見ますか|どう思いますか|白いと思う|黒いと思う)(?:の|んですか)?", line):
        return Dialogue(K.OPINION, int(m[1]), int(m[2]))
    if m := re.fullmatch(_ADDRESS + r"昨日(?:は)?(?:なんで|どうして|なぜ)" + _SEAT +
                         r"に(?:入れた|投票した|票を変えた)(?:の|んですか)?", line):
        return Dialogue(K.BALLOT, int(m[1]), int(m[2]))
    if m := re.fullmatch(_ADDRESS + r"昨日の?(?:投票|票)(?:の理由を教えて|の理由は|、?なんで変えたの|を変えたのはなぜ)", line):
        return Dialogue(K.BALLOT, int(m[1]))
    if question:
        return None
    if m := re.fullmatch(_PREFACE + _SEAT + r"(?:に(?:投票する|入れる)つもり|に投票する予定|を吊りたいです|"
                         r"(?:が怪しい|は黒い|が気になる|を疑ってる)(?:から|ので)[、,]?(?:今日は)?"
                         r"(?:そこを?吊りたい|吊りたい|吊ろう|そこに投票する|そこに入れる|投票する))", line):
        return Dialogue(K.NOMINATE, target=int(m[1]))
