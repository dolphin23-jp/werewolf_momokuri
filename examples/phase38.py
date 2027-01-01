"""Generate and independently replay F strategy trees, then publish Markdown and JSON."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path
from random import Random

from momokuri.claims import NAMES
from momokuri.discovery import TOWN, fo_worlds, opening_search
from momokuri.night import Rules, resolve
from momokuri.outcome import Side, evaluate
from momokuri.reports import describe, overview, technique
from momokuri.research import Observation, majority, study
from momokuri.roles import Role as R


def replay(worlds, root, alive, day=2):
    """Check every edge with the controller's order validation and terminal scoring.

    Re-score the same policy after relaxing ONLY the voting requirement. Do not
    tell it which of the possible voting failures or spy exits actually occurred.
    """
    rng = Random(0)
    edges = 0
    def visit(node, ids, seats, today):
        nonlocal edges
        if not node:
            return set(), set(), None
        order = node.order
        t = order.vote
        dusk = seats - {t}
        conditional, pending, pending_loss = set(), [], set()
        for j in ids:
            result = evaluate(worlds[j], dusk)
            if result is None:
                pending.append(j)
            elif result.side is Side.VILLAGE:
                conditional.add(j)
        groups = defaultdict(set)
        if node.branches or node.responses:
            trusted = {i for i in dusk if len({worlds[j][i] for j in pending}) == 1}
            for j in pending:
                w = worlds[j]
                for attack in sorted(dusk):
                    if w[attack] is R.WOLF:
                        continue
                    for depart in ([False, True] if any(w[i] is R.SPY for i in dusk) else [False]):
                        r = resolve(w, dusk, today, Rules(), rng, attack=attack,
                                    guards={a: b for a, b in order.guards if w[a] is R.HUNTER},
                                    divinations={a: b for a, b in order.scans if w[a] is R.SEER},
                                    revive=None, depart=depart)
                        edges += 1
                        live = dusk.difference(dict(r.deaths)) - {r.departed}
                        outcome = evaluate(w, live)
                        if outcome:
                            if outcome.side is not Side.VILLAGE:
                                pending_loss.add(j)
                            continue
                        readings = [(a, b, w[b] is R.WOLF) for a, b in r.divinations
                                    if a in live and a in trusted]
                        readings.extend((a, t, w[t] is R.WOLF) for a in sorted(live & trusted)
                                        if w[a] is R.MEDIUM)
                        groups[Observation(live, tuple(readings))].add(j)
            conditional.update(set(pending) - pending_loss)
        sure = {j for j in conditional if majority(worlds[j], seats, t)}
        if set(groups) != set(dict(node.branches)):
            raise ValueError("public branches disagree with the engine")
        children = []
        for obs, child in node.branches:
            js = groups[obs]
            ok, passed, tree = visit(child, sorted(js), obs.alive, today+1)
            sure -= js-ok
            conditional -= js-passed
            children.append(dict(alive=sorted(obs.alive), readings=obs.readings, next=tree))
        if sure != node.covered:
            raise ValueError("certificate disagrees with independent replay")
        return sure, conditional, dict(order=asdict(order), branches=children)
    sure, passed, tree = visit(root, range(len(worlds)), frozenset(alive), day)
    return sorted(sure), sorted(passed), tree, edges


def analyze(task):
    response, depth, target, black = task
    worlds = tuple(w for w in fo_worlds(response) if target is None or (w[target] is R.WOLF) == black)
    result = study("F", worlds, range(10), depth=depth, beam=2, budget=5000)
    sure, passed, tree, edges = replay(worlds, result, range(10))
    pairs = {tuple(i for i, r in enumerate(w) if r is R.WOLF) for w in worlds}
    return dict(shape=response.counts, pairs=len(pairs), target=target, black=black,
                **overview(result),
                tactic=technique(result.order), proposal=describe(result.order),
                strict=sure, conditional=passed, edges=edges, worlds=worlds, policy=tree)


def cases(depth):
    # With one seer, vary one first-night reading per infiltrated claim
    # group. Seats in that group are exchangeable before any other evidence.
    for response in opening_search()[0].responses:
        yield response, depth, None, None
        if response.counts[0] == 1:
            for i in range(1, len(TOWN)):
                if response.excess[i]:
                    for black in (True, False):
                        yield response, depth, 1+sum(response.counts[:i]), black


def readings(rows):
    found = [r for r in rows if r["covered"] == r["total"]]
    text = ["## 確定占いの初夜判定を加えた場合",
            "占いCOが1人の構成で、定員を超える各COの先頭の席を占った場合を別々に調べました。"
            f"黒と白を合わせた{len(rows)}条件のうち、全内訳で村勝ちを確認できたのは{len(found)}条件です。"
            f"この追加検査では延べ{sum(r['edges'] for r in rows):,}通りの夜の応手を再生しました。"]
    for row in found:
        shape = "・".join(map(str, row["shape"]))
        group = next(i for i in range(4) if row["target"] <= sum(row["shape"][:i+1]))
        color = "黒" if row["black"] else "白"
        text.append(f"### {shape}　{NAMES[TOWN[group]]}COの席{row['target']}に{color}")
        text.append(row["proposal"]+row["followup"]+
                    f"全{row['total']}内訳で確認。再検査した夜の応手は延べ{row['edges']:,}通りです。")
    text.append("|構成|初夜の判定|配役数|村票のみ|指定成立|\n|---|---|---:|---:|---:|")
    for row in rows:
        shape = "・".join(map(str, row["shape"]))
        color = "黒" if row["black"] else "白"
        text[-1] += (f"\n|{shape}|席{row['target']}に{color}|{row['total']}|"
                     f"{row['covered']}|{len(row['conditional'])}|")
    return text


def markdown(rows, depth):
    extra = [r for r in rows if r["target"] is not None]
    rows = [r for r in rows if r["target"] is None]
    titles = ["# 特殊F　初日狐の全員COから投票を読む",
              f"20構成で延べ{sum(r['total'] for r in rows):,}通りの配役を調べました。"
              f"選んだ手順をゲームエンジンで再検査した夜の応手は延べ{sum(r['edges'] for r in rows):,}通りです。",
              f"村側が正直に申告し、指定に従う前提で、投票{depth}回まで調べています。"
              "「村票のみ」は毎回、処刑候補本人を除いた村票だけで過半数を取れ、どの襲撃・離脱でも村が勝つ内訳数です。"
              "「指定成立」は同じ手順で毎回の処刑が通ると仮定した場合です。どちらも実戦勝率ではありません。",
              "構成の順は占い師・霊能者・狩人・村人。席0は妖狐です。席1から順に各COを人数分並べます。"
              "狂人入りとスパイ入りを両方含みます。基本の20構成では初夜の占い結果を使いません。全条件で、発言や投票の傾向を除外します。",
              *readings(extra),
              "## CO構成ごとの検証",
              "|構成|狼の組|配役数|初手候補|村票のみ|指定成立|初回の処刑案|\n"
              "|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        label = "・".join(map(str, row["shape"]))
        titles[-1] += (f"\n|{label}|{row['pairs']}|{row['total']}|{row['tried']}|"
                       f"{row['covered']}|{len(row['conditional'])}|席{row['vote']}|")
    best = max(rows, key=lambda x: x["covered"]/x["total"])
    proven = sum(r["covered"] == r["total"] for r in rows)
    titles += [f"候補手の範囲で全内訳に勝てた構成は{proven}/20です。"
               f"村票のみで確認できた割合が最も高い構成の一つは{'・'.join(map(str, best['shape']))}で、"
               f"{best['total']}通りのうち{best['covered']}通りです。"
               "未確認の内訳には、票不足のほか、探索の深さや候補手の制限も影響します。",
               "## 構成別の手順"]
    for r in rows:
        label = "・".join(map(str, r["shape"]))
        titles.append(f"### {label}　{r['tactic']}")
        titles.append(r["proposal"]+f"初票を村だけで通せる内訳は{r['votes']}/{r['total']}通り。"
                      f"続行した翌朝の生存狼の組は最大{r['worst']}通りです。")
    return "\n\n".join(titles)+"\n"


def export(folder, rows, depth):
    raw = json.dumps(dict(depth=depth, rows=rows), ensure_ascii=False)
    (folder/"study.json").write_text(raw, encoding="utf-8")
    (folder/"study.md").write_text(markdown(rows, depth), encoding="utf-8")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    (folder/"study.html").write_text(template.replace("@@study@@", raw.replace("<", r"\u003c")),
                                     encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--depth", type=int, choices=(2, 3, 4), default=3)
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True, parents=True)
    tasks = list(cases(args.depth))
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = []
        for row in pool.map(analyze, tasks):
            print(row["shape"], row["target"], row["black"], row["covered"],
                  len(row["conditional"]), row["total"], flush=True)
            rows.append(row)
    export(args.folder, rows, args.depth)


if __name__ == "__main__":
    main()
