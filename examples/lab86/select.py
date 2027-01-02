"""Select cases using public prefixes only. Hold out outcomes until the queue is fixed."""

import argparse
from .feedback import FIELDS, VERSION, predict
from hashlib import sha256
import json
from pathlib import Path
from random import Random

import torch
from .strategy import Values, features


def preference(d, i):
    """Human preference inputs, independent of private cards, actions and outcomes."""
    claims = {}
    black = white = nom = old = 0
    for e in d["events"]:
        if e["type"] == "speech":
            c = e.get("claim")
            if c:
                claims[e["actor"]] = None if c["retract"] else c["role"]
                if c["target"] == i:
                    black += c["is_wolf"] is True
                    white += c["is_wolf"] is False
            if e["day"] == d["day"] and e.get("nomination") == i:
                nom += 1
        if e["type"] == "ballot":
            old += sum(t == i for a, t in e["votes"])
    role = claims.get(i)
    return [
        round(x, 6)
        for x in (
            d["base"][i],
            d["adjusted"][i],
            d["pressure"][i] / 3,
            min(1, black),
            min(1, white),
            min(1, nom / 2),
            min(1, old / 3),
            int(role == "seer"),
            int(role == "medium"),
            int(bool(role)),
            int(i == 0),
        )
    ]


def select(rows, weights, feedback=None):
    torch.set_num_threads(1)
    x, mask, _ = features(rows)
    committee = []
    for params in weights:
        net = Values(x.shape[-1])
        net.load_state_dict({k: torch.tensor(v) for k, v in params.items()})
        with torch.no_grad():
            committee.append(net(x, mask))
    values = torch.stack(committee).masked_fill(~mask.unsqueeze(-1), -10000)
    mean = values.mean(0)
    scores = []
    for j, d in enumerate(rows):
        ids = sorted(set(d["alive"]) - {1})
        targets = sorted(ids, key=lambda i: float(mean[j, i].max()), reverse=True)
        votes = [int(v.flatten().argmax()) // 2 for v in values[:, j]]
        gap = max(abs(d["adjusted"][i] - d["base"][i]) for i in ids)
        margin = float(mean[j, targets[0]].max() - mean[j, targets[1]].max())
        picks = [max(ids, key=lambda i: d[k][i]) for k in ("base", "adjusted", "pressure")]
        disagreement = len(set(votes))
        # Rank by disagreements and close decisions, with explicit variant/day quotas below.
        score = (
            (len(set(picks + [targets[0]])) - 1) / 3
            + (disagreement - 1) / 2
            + gap
            + 1 / (1 + 20 * margin)
        )
        other = next((t for t in [*picks, targets[1]] if t != targets[0]), targets[1])
        d.update(
            key=d["record"]["checksum"][:16],
            score=score,
            picks=picks,
            votes=votes,
            gap=gap,
            margin=margin,
            compare=sorted([targets[0], other]),
            values={str(i): mean[j, i].tolist() for i in ids},
            pref={str(i): preference(d, i) for i in ids},
        )
        if feedback:
            if feedback["format"] != VERSION or tuple(feedback["fields"]) != FIELDS:
                raise ValueError("wrong preference model")
            choice, _ = predict(d["pref"], feedback["model"])
            d["mentor"] = choice
            # Seek fresh disagreements; never ask again about a fitted example.
            if choice != targets[0]:
                d["score"] += 1
        scores.append(d)
    queue = []
    rng = Random(860)
    for v in "ABCF":
        pool = sorted(
            (d for d in scores if d["variant"] == v and d["options"]), key=lambda d: -d["score"]
        )
        if len(pool) < 4 or not {2, 3}.issubset({d["day"] for d in pool}):
            raise ValueError(f"{v}: not enough fresh cases, collect additional blocks")
        for day in (2, 3, None):
            item = next(d for d in pool if not day or d["day"] == day)
            pool.remove(item)
            queue.append(dict(item, sample="priority"))
        queue.append(dict(rng.choice(pool), sample="random"))
    rng.shuffle(queue)
    # Interleave variants in each block. Random controls look identical until response.
    groups = {v: [d for d in queue if d["variant"] == v] for v in "ABCF"}
    return [groups[v][i] for i in range(4) for v in "ABCF"]


def run(folder, policy, path, model=None):
    files = sorted(folder.glob("*.json"))
    rows = [d for p in files if (d := json.loads(p.read_text()))]
    if len(set(d["record"]["checksum"] for d in rows)) != len(rows):
        raise ValueError("duplicate prefix")
    feedback = json.loads(model.read_text()) if model else None
    if feedback:
        seen = set(feedback["answered"])
        rows = [d for d in rows if d["record"]["checksum"][:16] not in seen]
    if not rows:
        raise ValueError("no fresh cases, collect additional blocks")
    queue = select(rows, json.loads(policy.read_text()), feedback)
    key = sha256(json.dumps(queue, sort_keys=True).encode()).hexdigest()[:16]
    data = dict(id=key, attempted=len(files), eligible=len(rows), cases=queue)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
    print(key, len(rows), [(d["variant"], d["day"], d["compare"]) for d in queue])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("policy", type=Path)
    p.add_argument("path", type=Path)
    p.add_argument("--model", type=Path)
    a = p.parse_args()
    run(a.folder, a.policy, a.path, a.model)
