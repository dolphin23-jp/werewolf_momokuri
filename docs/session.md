# 円卓での参加と観戦

[Session](../momokuri/session.py) は特殊A・B・C・Fを1局ずつ進めます。席0は初日犠牲者用です。席1〜9のうち1席を人間が担当し、残り8席をAIが担当します。`human=None` なら9席すべてがAIです。初日席も能力を使えます。生存したり蘇生したりした場合はAIが操作します。

## 占いを依頼して返事を聞く

リポジトリ直下で実行できます。この例では特殊Aの席1が村人です。席6が占い師を名乗るまで発言を読み、自分を占ってほしいと頼みます。

```python
from momokuri.session import Session

game = Session("A", seed=1, human=1, requested="villager", samples=1)
game.act({"type": "step"})  # 初夜を解決
for _ in range(10):
    if game.state()["claims"][6] == "seer":
        break
    game.act({"type": "step"})
game.act({"type": "speak", "text": "席6、席1を占って"})
game.act({"type": "step"})
print(game.state()["events"][-1]["text"])
```

この局では席6が賛成します。承諾したAIは、実際にその能力を持ち、夜にも対象が有効なら依頼先を選びます。騙りもあるため、承諾だけで役職は確定しません。[質問・依頼・返答の書式](dialogue.md)に合わない通常の自由文もログに残りますが、AIが意味を解釈できる範囲は定型表現に限られます。

## 画面からの操作

`Session(variant="A", seed=0, human=1, requested=None, samples=2)` で開始します。`requested` は希望役職の小文字名または `Role`、省略時は無作為です。`samples` はAIが各候補を試す初回の回数です。増やすと計算に時間がかかります。

画面は `state()` を読み、操作ごとに `act({...})` を1回呼んでから再取得します。[ブラウザー用の窓口](../web/bridge.py) は `type="start"` で[記録付きセッション](record.md)を作り、以後は同じ操作を受け取ります。戻り値の `state` が表示用の状態、`record` は保存専用です。後者を他席の推理や会話に渡してはいけません。

| 状況 | 送る操作 |
|---|---|
| 夜に `need` が空 | `{"type":"step"}` で朝へ。初夜の襲撃は席0に固定 |
| 夜に `attack`・`divine`・`guard`・`revive`・`depart` が必要 | `{"type":"night","target":3}` のように `targets` から選ぶ。蘇生見送りとスパイの残留は `null`、離脱は自分の席番号 |
| 狼の夜 | `{"type":"whisper","text":"明日は潜伏するよ"}`。初夜の騙り担当は `fake_seer`、連携は `play` に `distance` または `feud` を任意指定。人間の狼が襲撃先を決める |
| 昼 | `step` でAIが最大1回発言。人間は途中で自由に発言できる。`discussion_done` が真ならAIは発言待ち。生存中の参加者は `{"type":"end_day"}` で投票へ進める |
| CO・結果・撤回 | `{"type":"claim","role":"seer","night":1,"target":4,"is_wolf":false}`。役職だけのCOも可能。撤回時は役職に `"retract":true` を添える |
| 投票の提案・指摘・反論 | `{"type":"nominate","target":4}`。指摘は `challenges`、反論は `replies` から0始まりで選び、`{"type":"challenge","index":0}` または `{"type":"rebut","index":0}` |
| 投票 | `need="vote"` なら `{"type":"vote","target":4}`。昼の早期投票も可能。投票済みなら投票時間に `step` で開票。同票なら再投票 |
| 観戦・死亡中 | `step` でAIの議論・開票・夜を進める。観戦中または終局後は `{"type":"pov","seat":3}` で視点変更。`null` で公開視点 |

## 情報の扱いと検証

- `phase` は `night`・`day`・`voting`・`ended`。日付は `day`、残り時間は `minutes`、投票回は `round`、生存席は `alive` です。
- `unanswered` は手番の参加者宛ての未回答の質問や依頼を、当日の発言番号で新しい順に返します。AIの発言は表示時に[人物の話し方](voices.md)を適用します。
- `pov` から見える役職だけが `roles` に入り、不明席は `null` です。`claims` は公開COです。`events` は公開ログ、`private` はその席の夜行動や狼の相談、`own_vote` は自分の未開票の票です。死亡後も参加者の視点は固定されます。画面には `state()` の内容だけを渡してください。
- 終局後は `outcome.side` が決着、`outcome.winners` が個人勝者です。`review.reports` は実際の夜行動と死因、`review.plans` はAIの発言時の戦術、`review.decisions` はAIの候補順位・他席からの見られ方の推定・判断の補正理由を含みます。各狼の襲撃提案と実際の襲撃先は異なる場合があります。少数試行の勝率にはばらつきがあります。
- `python -m unittest tests.test_session -v` で全4配役の参加・観戦、秘密情報、役職報告、早期投票、占い依頼から夜の実行までを確認できます。
