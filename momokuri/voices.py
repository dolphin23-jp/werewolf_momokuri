"""Presentation only. Render one AI speech from its public prefix, never the speaker's card."""

from collections.abc import Sequence
from dataclasses import dataclass

from .claims import NAMES
from .events import DialogueKind, Speech
from .roles import Role


@dataclass(frozen=True)
class _Voice:
    person: str
    announce: str
    verdict: str
    ask: str
    why: str
    request: str
    refuse: str
    agree: str
    concern: str
    suspect: str
    vote: str
    hang: str


# Seat identity is fixed even when the same character draws a different role.
_CAST = (
    # 村長 — let each person speak.
    _Voice("私", "皆に伝えておこう。{}CO。", "の判定は{}だ。",
           "君の意見も聞こう。誰を疑っている？", "そう考えた理由も聞かせてくれるかい？",
           "もらえるかい？", "今は答えを控えよう。", "よろしい、賛成だ。", "が気にかかる。",
           "を疑っている。", "に票を入れたい。", "を吊るのがいいと思う。"),
    # モモ — warm, direct questions.
    _Voice("私", "{}COするね。", "は{}だったよ。",
           "ねえ、今は誰が怪しいと思う？", "どうしてそう思ったの？",
           "くれるかな？", "ごめんね、今は言わずにおくね。", "うん、賛成！", "がちょっと気になるな。",
           "を疑ってるよ。", "に入れたいな。", "を吊りたいな。"),
    # レオン — short and plain.
    _Voice("俺", "{}COだ。", "は{}。",
           "誰を怪しんでる？", "根拠を聞かせてくれ。",
           "くれるか？", "今は伏せる。", "賛成だ。", "が引っかかる。",
           "を疑ってる。", "に入れたい。", "を吊りたい。"),
    # リリィ — conversational and inviting.
    _Voice("あたし", "あたしからいい？　{}CO。", "の結果は{}だったよ。",
           "ひとり挙げるなら、誰が気になる？", "そこ、もう少し詳しく聞いてもいい？",
           "もらえないかな？", "それはまだ内緒にしておくね。", "それなら賛成。", "が気になってるんだ。",
           "を疑ってるんだ。", "に一票入れたいな。", "を吊りたいんだ。"),
    # シオン — careful phrasing and an interest in evidence.
    _Voice("私", "{}COです。", "の判定は{}でした。",
           "現時点で、誰に疑いを持っていますか？", "判断の根拠を教えてください。",
           "いただけますか？", "今は回答を控えます。", "賛成です。", "が気になります。",
           "を疑っています。", "に投票したいです。", "を吊りたいです。"),
    # ガルド — brisk, collaborative.
    _Voice("俺", "先に言っとくぞ。{}COだ。", "は{}だった。",
           "ずばり、誰が怪しいと思う？", "そう見た決め手は何だ？",
           "くれないか？", "今は言わないでおくぞ。", "よし、賛成だ。", "がどうも気になるな。",
           "を怪しんでる。", "に票を入れたいぞ。", "を吊りたいところだ。"),
    # ノエル — attentive to how an interpretation arose.
    _Voice("私", "私から一つ。{}CO。", "に出たのは{}だよ。",
           "今、誰に疑いを向けてる？", "何がそう思わせたのかな？",
           "もらえるかな？", "今は伏せておきたいな。", "その案に賛成だよ。", "が気にかかるね。",
           "を疑っているよ。", "に投票したいな。", "を吊りたいと思ってる。"),
    # ルカ — quiet, informal.
    _Voice("僕", "僕は{}CO。", "は{}だった。",
           "今のところ、誰を疑ってる？", "どうしてそう考えたの？",
           "くれる？", "今は黙っておくよ。", "うん、賛成。", "が気になるんだ。",
           "を疑ってるんだよ。", "に入れたいと思う。", "を吊りたいんだ。"),
    # ツバキ — measured, courteous.
    _Voice("わたし", "{}COいたします。", "は{}です。",
           "どなたを疑っているのか、伺ってもいいですか？", "その理由も伺えますか？",
           "くださいませんか？", "今はお答えを控えますね。", "ええ、賛成です。", "が気にかかります。",
           "を疑っています。", "に一票入れたいです。", "を吊りたいと思います。"),
    # フィン — lively, keen to hear the story.
    _Voice("僕", "みんな、聞いて。{}CO！", "は{}と出たよ。",
           "君の話も聞きたいな。誰を疑ってる？", "その話、どうしてそうなったの？",
           "くれないかい？", "その話は今は伏せておくよ。", "いいね、賛成！", "が気になるね。",
           "を疑ってるよ。", "に一票入れたいね。", "を吊りたいね。"),
)

_UNDECIDED = (
    "まだ一人には絞れん。占いの報告と皆の意見を聞いてから決めよう。",
    "まだ迷ってるの。占いの結果も、みんなの考えも聞いてから決めたいな。",
    "まだ絞れない。占いの報告とみんなの意見を聞いて決める。",
    "一人だけっていうと迷うなあ。占いの話とみんなの意見を聞いてから決めたいよ。",
    "まだ候補を絞れません。占い報告と皆さんの意見を聞いて判断します。",
    "一人に絞るのはまだ早いな。占いの結果とみんなの意見を聞いて決めたい。",
    "占いの報告とみんなの話を聞いてから決めたいな。今は一人に絞れないよ。",
    "まだ迷ってる。占いの結果を聞いて、みんなの意見も聞いて、それから決めたい。",
    "今は一人に決めかねます。占いの結果も皆さんのお話も伺いたいです。",
    "占いの話も、みんなの言い分も聞きたいな。まだ誰か一人は選べないよ。",
)
_OPINION = (
    "について、君の見方を聞こうか。", "のこと、どう思う？", "をどう見る？",
    "って、どう見えてる？", "についての意見を聞かせてください。",
    "のことはどう思ってるんだ？", "はどう映ってるのかな？",
    "はどう思う？", "のこと、どうお考えですか？", "の話も聞きたいな。どう見てる？",
)


def _tone(actor, casual, plain, polite):
    if actor in (4, 8):
        return polite
    if actor in (0, 2, 5):
        return plain
    return casual


def _register(actor, text):
    """Change familiar clauses, leaving new or unrecognised arguments intact."""
    if actor in (4, 8):
        endings = (
            ("は偽だよ。", "は偽物です。"), ("を信じる。", "を信じます。"),
            ("は信じにくい。", "は信じにくいです。"), ("が割れたね。", "が割れましたね。"),
            ("と逆だね。", "と逆ですね。"), ("からだよ。", "からです。"),
            ("を占うよ。", "を占います。"), ("を護衛するよ。", "を護衛します。"),
            ("を蘇生してみるよ。", "の蘇生を試みます。"), ("に入れたい。", "に入れたいです。"),
            ("を疑っているよ。", "を疑っています。"), ("を推したよね。", "を推しましたね。"),
            ("に入れたよ。", "に入れました。"), ("に変えたよ。", "に変えました。"),
            ("のは認めるよ。", "のは認めます。"), ("ていたのは本当だよ。", "ていたのは本当です。"),
            ("と考え直したんだ。", "と考え直しました。"), ("は分からないよ。", "は分かりません。"),
            ("かも。", "かもしれません。"), ("のかな。", "のでしょうか。"),
            ("は確かだよ。", "は確かです。"),
            ("を出してるよ。", "を出しています。"), ("のか聞かせて。", "のか聞かせてください。"),
            ("を少し疑ってる。", "を少し疑っています。"), ("は少し疑ってる。", "は少し疑っています。"),
            ("ひとまず信じているよ。", "ひとまず信じています。"),
            ("は判断を保留したい。", "は判断を保留したいです。"),
            ("考え直したよ。", "考え直しました。"), ("見直したよ。", "見直しました。"),
            ("はまだ信じきれない。", "はまだ信じきれません。"),
            ("を推すよ。", "を推します。"), ("を推しているから。", "を推しているからです。"),
            ("は同じだよ。", "は同じです。"), ("と同じだよ。", "と同じです。"),
            ("と報告したよ。", "と報告しました。"), ("を引き受けたよ。", "を引き受けました。"),
            ("は少し弱まったよ。", "は少し弱まりました。"), ("が強まったよ。", "が強まりました。"),
        )
    elif actor in (0, 2, 5):
        endings = (("だよ。", "だ。"), ("を占うよ。", "を占う。"), ("を護衛するよ。", "を護衛する。"),
                   ("を蘇生してみるよ。", "の蘇生を試す。"), ("を疑っているよ。", "を疑っている。"),
                   ("を出してるよ。", "を出している。"), ("のか聞かせて。", "のか聞かせてくれ。"),
                   ("のは認めるよ。", "のは認める。"), ("に入れたよ。", "に入れた。"),
                   ("と考え直したんだ。", "と考え直した。"), ("ひとまず信じているよ。", "ひとまず信じる。"))
    else:
        endings = ()
    for old, new in endings:
        text = text.replace(old, new)
    return text


def _claim(event, own, style):
    c = event.claim
    role = NAMES[c.role]
    if c.retract:
        return role + ("COを撤回します。" if event.actor in (4, 8) else "COを撤回するよ。")
    previous = [e.claim for e in own if e.claim]
    continuing = previous and previous[-1].role is c.role and not previous[-1].retract
    lead = role + "CO。" if continuing else style.announce.format(role)
    if c.night is None:
        return lead
    when = f"{c.night}日目の夜"
    if c.is_wolf is not None:
        mark = "●" if c.is_wolf else "○"
        if continuing and len(previous) % 2:
            return f"{lead}{when}は席{c.target}に{mark}。"
        return f"{lead}{when}、席{c.target}" + style.verdict.format(mark)
    # A report of an attempted revival says nothing about success.
    action = "を護衛し" if c.role is Role.HUNTER else "の蘇生を試み"
    if continuing and len(previous) % 2:
        return f"{lead}席{c.target}{action}たのは{when}" + _tone(event.actor, "だよ。", "だ。", "です。")
    ending = _tone(event.actor, "たよ。", "た。", "ました。")
    return f"{lead}{when}、席{c.target}{action}{ending}"


def _dialogue(event, own, history, style):
    text = event.text
    kind = event.dialogue.kind
    repeated = sum(1 for e in own if e.dialogue and e.dialogue.kind == kind) % 2
    if kind is DialogueKind.ASK:
        question = _tone(event.actor, "今、誰を疑ってる？", "疑っているのは誰だ？", "今は誰を疑っていますか？")
        if not repeated:
            question = style.ask
        return text.replace("誰を疑ってる？", question)
    if kind is DialogueKind.OPINION:
        return text.replace("をどう思う？", _OPINION[event.actor])
    if kind is DialogueKind.WHY:
        question = _tone(event.actor, "そう考えたのはどうして？", "その理由は？", "なぜそう思われたのですか？")
        if not repeated:
            question = style.why
        # Only refer to a proposal if it was the addressee's last public speech today.
        previous = next((e for e in reversed(history) if isinstance(e, Speech)
                         and e.actor == event.dialogue.to and e.day == event.day), None)
        if previous and previous.nomination is not None and text == f"席{previous.actor}、その理由を聞かせて？":
            ending = _tone(event.actor, "たね。", "たな。", "ましたね。")
            question = f"さっき席{previous.nomination}を挙げ{ending}" + question
        return text.replace("その理由を聞かせて？", question)
    if kind is DialogueKind.ANSWER and event.dialogue.target is None:
        return text.replace("まだ一人に絞れないな。占いの報告とみんなの意見を聞いて決めたい。",
                            _UNDECIDED[event.actor])
    if kind is DialogueKind.REFUSE:
        brief = _tone(event.actor, "今は言わないでおくね。", "今は答えない。", "今は答えを伏せます。")
        return text.replace("今は答えを伏せておくよ。", brief if repeated else style.refuse)
    if kind is DialogueKind.AGREE:
        brief = _tone(event.actor, "それに賛成。", "その案に賛成だ。", "その案に賛成します。")
        return text.replace("賛成。", brief if repeated else style.agree, 1)
    if kind is DialogueKind.DISSENT:
        return text.replace("反対だよ。", _tone(event.actor, "反対だよ。", "反対だ。", "反対です。"))
    brief = _tone(event.actor, "もらってもいい？", "もらえるか？", "いただけないでしょうか？")
    return text.replace("くれない？", brief if repeated else style.request)


def voice(event: Speech, history: Sequence[object] = ()) -> str:
    """Render an AI Speech; history must end just before this event."""
    style = _CAST[event.actor]
    own = [e for e in history if isinstance(e, Speech) and e.actor == event.actor]
    if event.claim:
        return _claim(event, own, style)
    text = _dialogue(event, own, history, style) if event.dialogue else event.text
    # Preserve the complete public argument, including its qualifiers, numbers,
    # cited results and the distinction between proposing and casting a vote.
    text = text.replace("私の●の席", "私が●を出した席")
    text = text.replace("投票先が違ったのはどうして？", "提案と違う人に入れたのはどうして？"
                        if event.actor in (1, 3, 6, 7, 9) else "提案と投票が違ったのはなぜ？")
    text = text.replace("に投票したい。", style.vote).replace("を吊りたい。", style.hang)
    text = text.replace("が気になる。", style.concern)
    text = text.replace("を疑ってる。", style.suspect).replace("を疑うよ。", style.suspect)
    return _register(event.actor, text.replace("私", style.person))
