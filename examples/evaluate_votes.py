"""固定対局の公開情報で、過去の投票を推理に使う効果を測る。"""

import json
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from pathlib import Path

from momokuri import Claim, Game, Phase, ReasonKind, Rebuttal, RebuttalKind, Role, Tactic, VoteReason, infer
from momokuri.votes import describe


TARGETS = {
    "wolf": (Role.WOLF,),
    "fox": (Role.FOX,),
    "hostile": (Role.WOLF, Role.MADMAN, Role.SPY, Role.FOX),
}


def _claim(c):
    return Claim(Role(c["role"]), c["night"], c["target"], c["is_wolf"], c["retract"])


def _reason(item):
    source = item["reason"]
    reason = VoteReason(**{**source, "kind": ReasonKind(source["kind"])})
    if reason.actor != item["target"]:
        raise ValueError("投票提案と根拠が一致しません")
    return reason


def _ordered_day(game, streams, on_rebuttal, on_nomination):
    """Replay the original speech order so that daily reply ordinals stay valid."""
    order = streams["speech_order"]
    while order and order[0][0] == game.day:
        day, actor, kind, minutes, text, *extra = order.popleft()
        trust, = extra or [None]

        def take(name):
            item = streams[name].popleft() if streams[name] else None
            if not item or (item["day"], item["actor"]) != (day, actor):
                raise ValueError("発言順と発言記録が一致しません")
            return item

        if kind == "silence":
            # Only the majority decision is public. It consumes no speech ordinal.
            for seat in sorted(game.alive)[:len(game.alive) // 2 + 1]:
                game.silence(seat)
            continue
        before = game.view(actor) if on_nomination and kind in ("nomination", "challenge") else None
        if kind == "speech":
            game.speak(actor, text, trust=trust)
        elif kind == "claim":
            game.claim(actor, _claim(take("claims")))
        elif kind == "nomination":
            item = take("nominations")
            cites = tuple(item["cites"]) if "cites" in item else None
            game.nominate(actor, item["target"], text, trust=trust, cites=cites)
        elif kind == "challenge":
            item = take("arguments")
            if item["target"] != take("nominations")["target"]:
                raise ValueError("投票提案の対象が一致しません")
            text = item["text"]
            reason = _reason(item)
            game.challenge(actor, reason, recall=text != describe(reason, game.view().events))
        elif kind == "rebuttal":
            item = take("rebuttals")
            text = item["text"]
            game.rebut(actor, Rebuttal(item["reply_to"], RebuttalKind(item["kind"]),
                                      item["source"], item["round"]))
        else:
            raise ValueError(f"不明な発言種別 {kind}")

        event = game.view().events[-1]
        if event.text != text or event.minutes != minutes or event.trust != trust:
            raise ValueError("発言内容または消費時間が記録と異なります")
        if before is not None:
            on_nomination(before, event)
        if kind == "rebuttal" and on_rebuttal is not None:
            on_rebuttal(game, event)


def _snapshots(row, on_rebuttal=None, on_nomination=None, on_first_ballot=None):
    """Yield public views. A trusted observer may inspect each reply just after it is sent."""
    game = Game(row["variant"], seed=row["seed"], roles=tuple(map(Role, row["roles"])))
    streams = {}
    if "speech_order" in row:
        streams = {k: deque(row.get(k, ())) for k in
                   ("speech_order", "claims", "nominations", "arguments", "rebuttals")}
    elif row.get("rebuttals"):
        raise ValueError("反論のある対局に発言順がありません")

    # Legacy logs kept claims and nominations separately and had no replies.
    citations = {}
    for item in (() if streams else row.get("arguments", ())):
        key = item["day"], item["actor"], item["target"]
        if key in citations:
            raise ValueError("投票提案と根拠が一致しません")
        citations[key] = _reason(item)
    ballots = deque(row["ballots"])
    for night in row["nights"]:
        if streams:
            for w in row.get("whispers", ()):
                if w["night"] == game.day:
                    game.whisper(w["actor"], w["text"], fake_seer=w["fake_seer"],
                                 play=Tactic(w["play"]) if w.get("play") is not None else None)
        game.resolve_night(
            attack=night["attack"], divinations=dict(night["divinations"]),
            guards=dict(night["guards"]), revive=night["revival_target"],
            depart=night["departure_requested"],
        )
        if game.reports[-1].revived != night["revived"]:
            raise ValueError("蘇生結果が記録と異なります")
        if game.phase is Phase.ENDED:
            break
        day = game.day
        if streams:
            _ordered_day(game, streams, on_rebuttal, on_nomination)
        else:
            for c in row["claims"]:
                if c["day"] == day:
                    game.claim(c["actor"], _claim(c))
            for n in row["nominations"]:
                if n["day"] == day:
                    reason = citations.pop((day, n["actor"], n["target"]), None)
                    if reason:
                        game.challenge(n["actor"], reason)
                    else:
                        game.nominate(n["actor"], n["target"], f"席{n['target']}を推します。")
        if day >= 3 and game.phase is Phase.DAY:
            yield game.view()
        while ballots and ballots[0]["day"] == day:
            ballot = ballots.popleft()
            if game.phase not in (Phase.DAY, Phase.VOTING) or ballot["round"] != game.round:
                raise ValueError("投票回数が記録と異なります")
            if on_first_ballot and game.round == 1:
                if game.phase is Phase.DAY:
                    game.open_voting()
                on_first_ballot(game)
            for voter, target in ballot["votes"]:
                game.vote(voter, target)
            if game.phase is Phase.VOTING and game.round == ballot["round"]:
                raise ValueError("開票に必要な票が不足しています")
    if ballots:
        raise ValueError("再生されなかった投票記録があります")
    if citations:
        raise ValueError("対応する投票提案のない根拠があります")
    if any(streams.values()):
        raise ValueError("再生されなかった発言記録があります")
    if (game.outcome is None or game.outcome.side != row["side"]
            or game.alive != set(row["alive"]) or game.outcome.winners != set(row["winners"])):
        raise ValueError("終局結果が記録と異なります")


def _scores(totals):
    n = totals["predictions"]
    result = {key: totals[key] for key in ("games", "snapshots", "predictions")}
    for name in TARGETS:
        before, after = (totals[name, enabled] / n if n else None for enabled in (False, True))
        result[name] = {"before": before, "after": after, "delta": after - before if n else None}
    return result


def evaluate(report: dict) -> dict:
    """Paired binary Brier scores, weighting each living seat on each day equally."""
    totals = defaultdict(Counter)
    for row in report["games"]:
        if row["mode"] != "talk":
            continue
        counts = totals[row["variant"]]
        counts["games"] += 1
        try:
            for view in _snapshots(row):
                counts["snapshots"] += 1
                beliefs = [infer(view, use_votes=enabled, use_intents=False, use_lines=False)
                           for enabled in (False, True)]
                for seat in sorted(view.alive):
                    predictions = [b.distribution(seat) for b in beliefs]
                    truth = Role(row["roles"][seat])
                    counts["predictions"] += 1
                    for name, roles in TARGETS.items():
                        for enabled, p in zip((False, True), predictions):
                            counts[name, enabled] += (sum(p[r] for r in roles) - (truth in roles)) ** 2
        except ValueError as exc:
            raise ValueError(f"特殊{row['variant']} seed={row['seed']}　{exc}") from exc
    if not totals:
        raise ValueError("会話ありの対局がありません")
    return {"summary": {v: _scores(c) for v, c in sorted(totals.items())},
            "overall": _scores(sum(totals.values(), Counter()))}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="ベンチマークJSON")
    parser.add_argument("--json", type=Path, help="スコアの保存先")
    args = parser.parse_args()
    scores = evaluate(json.loads(args.report.read_text(encoding="utf-8")))
    print("3日目以降の初回投票前。Brierスコアは投票情報なし → あり。低いほど良好。")
    for label, data in [*scores["summary"].items(), ("全体", scores["overall"])]:
        print(f"{label}　{data['games']}局　{data['snapshots']}局面　延べ{data['predictions']}席")
        if data["predictions"]:
            for key, title in zip(TARGETS, ("狼", "狐", "狼・狂・スパイ・狐")):
                s = data[key]
                print(f"  {title}　{s['before']:.6f} → {s['after']:.6f}（差 {s['delta']:+.6f}）")
    if args.json:
        args.json.write_text(json.dumps(scores, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
