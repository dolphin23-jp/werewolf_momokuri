"""Explain public policy searches without exposing an actual hidden deal."""
from dataclasses import asdict

from ._testimony import testimony
from .inference import _select, infer
from .research import Order, study
from .roles import Role as R


def arrows(pairs):
    return "、".join(f"席{i}→席{t}" for i, t in pairs)


def describe(order):
    parts = [f"席{order.vote}を処刑" if order.vote is not None else "夜から開始"]
    if order.scans:
        parts.append("占いは" + arrows(order.scans))
    if order.guards:
        parts.append("護衛は" + arrows(order.guards))
    if order.revive is not None:
        parts.append(f"蘇生は席{order.revive}")
    return "。".join(parts) + "。"


def technique(order, variant="F"):
    parts = []
    if variant != "F" and order.guards:
        parts.append("狩人の護衛先")
    elif len(order.guards) == 2 and all((t, i) in order.guards for i, t in order.guards):
        parts.append("狩人候補の相互護衛")
    elif len(order.guards) > 1:
        parts.append("集中護衛" if len(set(dict(order.guards).values())) == 1 else "分担護衛")
    if len(order.scans) > 1 and len(set(dict(order.scans).values())) > 1:
        parts.append("占い先の分担" if variant == "A" else "占い候補別の指定")
    if order.revive is not None:
        parts.append("蘇生の指定")
    return "と".join(parts) or "処刑順の検討"


def hypotheses(public, limit=16):
    """Conditional on honest active town declarations. Stratify by roster index."""
    if public.seat is not None or public.private or public.known_roles or public.outcome:
        raise ValueError("use a public pre-ballot snapshot")
    facts = infer(public, use_claims=False, use_votes=False, use_rebuttals=False)
    idx, bits = facts._index, facts._possible
    _, support = testimony(idx, public)
    for i, mask in support.items():
        for role in (R.WOLF, R.MADMAN, R.SPY, R.FOX, R.BAT, R.SLAVE):
            mask |= idx.mask(i, role)
        bits &= mask
    if public.rules.spy_rate == 0:
        bits &= ~idx.spy
    if public.rules.spy_rate == 1 and public.variant == "F":
        bits &= idx.spy
    n = bits.bit_count()
    size = min(n, limit)
    return n, tuple(idx.roster(_select(bits, (2*k+1)*n//(2*size))) for k in range(size))


def followup(result):
    if result.witness:
        _, action, morning = result.witness
        if action is None:
            return "指定どおりに処刑した時点で村が負ける内訳があります。"
        attack, depart, revived = action
        extra = "、スパイが離脱を選択" if depart else ""
        if revived is not None:
            extra += f"、席{revived}が蘇生"
        outcome = ("以降の村勝ちを確認できません" if morning in dict(result.branches)
                   else "その朝に村が負けます")
        return f"反例候補の一つは席{attack}への襲撃{extra}です。この分岐では{outcome}。"
    if not result.proven:
        return "処刑候補を除く村票が足りない内訳があります。"
    targets = sorted({child.order.vote for _, child in result.branches if child})
    if len(targets) == 1:
        return f"翌朝も続く全{len(result.branches)}分岐で、次の処刑先は席{targets[0]}です。"
    if targets:
        return "翌朝の情報で、次の処刑先を" + "・".join(f"席{i}" for i in targets) + "から選べます。"
    return "この処刑で村が勝ちます。"


def overview(result):
    return dict(total=result.total, covered=len(result.covered), tried=result.tried,
                votes=result.votes, responses=result.responses, danger=result.danger,
                worst=result.worst, horizon=max(2, result.ballots), followup=followup(result),
                **asdict(result.order))


def report(public, lines):
    intro = {
        "A": "占い師2人の占い先を比較。蝙蝠の票は村票に数えません。",
        "B": "貴族を噛むと生存中の奴隷が身代わりになります。奴隷の票は見込みません。",
        "C": "3日目以降は蘇生の成功・失敗をどちらも調べます。蘇生した狼や狐も勝敗に含めます。",
        "F": "スパイが離脱する場合も残る場合も調べ、死因を村の判断材料から外します。",
    }[public.variant]
    rows = []
    for line in lines:
        if trial := line.get("trial"):
            rows.append(dict(day=line["day"], **trial, population=trial["total"]))
    if not rows:
        n, worlds = hypotheses(public)
        if worlds:
            result = study(public.variant, worlds, public.alive, day=public.day,
                           rules=public.rules, depth=2, beam=4)
            rows.append(dict(day=public.day, population=n, **overview(result)))
    return render(public.variant, intro, rows)


def render(variant, intro, rows):
    text = [f"# 特殊{variant}　戦術研究レポート", intro,
            "初票前の公開情報を使った検討です。村側が正直に申告し、指示と確定役の結果報告を守ると仮定します。"
            "候補本人の票を除いても過半数を取れる場合だけ、処刑を保証します。"]
    for row in rows:
        order = Order(row["vote"], row["guards"], row["scans"], row.get("revive"))
        n, size = row["population"], row["total"]
        text.append(f"## {row['day']}日目　{technique(order, variant)}")
        if n > size:
            text.append(f"候補{n:,}通りから{size}通りを等間隔に抽出した参考例です。全内訳の保証はありません。")
        if "adopted" in row:
            text.append("村の提案に採用しました。" if row["adopted"] else
                        "比較用の探索結果です。実際の提案は「詰み筋と狼の対抗策」で確認できます。")
        else:
            text.append("終局後の研究案です。各席には、実際に持つ能力の指示だけが適用されます。")
            if variant == "C" and row["day"] >= 3 and order.revive is None:
                text.append("魔術師が生きていれば、この案では蘇生を見送ります。")
        text.append(describe(order))
        text.append(f"初手{row['tried']}案を比較。選んだ案で村票が足りる内訳は{row['votes']}/{size}通り。"
                    f"投票{row['horizon']}回以内に全応手に勝てると確認した内訳は{row['covered']}/{size}通りです。")
        text.append(row["followup"])
        if row["danger"]:
            text.append(f"{row['danger']}通りでは、指定が通っても翌朝までに狼か狐が勝つ展開があります。")
        elif row["worst"]:
            text.append(f"続行する朝に残る生存狼の組は最大{row['worst']}通りです。")
    if not rows:
        text.append("申告と公開情報を両立できる内訳がないため、判断を保留しました。")
    text.append("内訳数は実戦の勝率ではありません。探索範囲に勝ち筋が見つからない場合も、敗北は確定しません。")
    return dict(rows=rows, markdown="\n\n".join(text)+"\n")
