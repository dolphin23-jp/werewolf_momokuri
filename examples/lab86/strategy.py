"""Counterfactual value learning. A deal is one observation, never one per arm."""

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from examples.lab81.train import Model, MEMBER
from examples.lab81.transfer import restore
from momokuri._model81 import MODEL
from momokuri.public_graph import encode
from .arena import SCHEMA

REWARD = {"village": 1, "draw": 0, "wolves": -1, "fox": -1}
GROUPS = ("train", "valid", "test", "external")


def load(root):
    config = json.loads((root / "config.json").read_text())
    sizes = config["sizes"]
    start = config["start"]
    if (
        config != dict(schema=SCHEMA, start=start, sizes=sizes)
        or type(start) != int
        or start < 0
        or start % 16
        or len(sizes) != 4
        or any(n <= 0 or n % 16 for n in sizes)
    ):
        raise ValueError("wrong experiment")
    groups = {k: [] for k in GROUPS}
    seen = 0
    for path in sorted(root.glob("part-*.jsonl")):
        if path.stem != f"part-{seen:08}":
            raise ValueError("unexpected shard")
        with path.open() as f:
            for line in f:
                row = json.loads(line)
                split = GROUPS[int(np.searchsorted(np.cumsum(sizes), seen, side="right"))]
                if row is not None:
                    ids = row["alive"]
                    if (
                        row["seed"] != start + seen
                        or row["variant"] != "ABCF"[seen % 4]
                        or row["style"] != (2 if split == "external" else (seen // 4) % 2)
                        or 1 not in ids
                        or row["baseline"] not in set(ids) - {1}
                        or [a[:2] for a in row["arms"]]
                        != [[i, s] for i in ids if i != 1 for s in (0, 1)]
                    ):
                        raise ValueError("unpaired or overlapping samples")
                    for target, speech, side, executed, votes in row["arms"]:
                        if (
                            sorted(dict(votes)) != ids
                            or dict(votes)[1] != target
                            or any(i == j or j not in ids for i, j in votes)
                            or side not in REWARD
                        ):
                            raise ValueError("invalid intervention")
                    groups[split].append(row)
                seen += 1
    if seen != sum(sizes):
        raise ValueError("incomplete experiment")
    return groups


def graph(d):
    return encode(restore(d["variant"], dict(day=d["day"], alive=d["alive"], history=d["events"])))


@torch.no_grad()
def features(rows):
    # A production snapshot and a fast simulated village use the same public fields.
    net = Model()
    net.load_state_dict({k: torch.tensor(v) for k, v in MODEL["weights"].items()})
    batches = []
    for i in range(0, len(rows), 256):
        n, e = [
            torch.tensor(x, dtype=torch.float32)
            for x in zip(*(graph(d) for d in rows[i : i + 256]))
        ]
        n = n.minimum(torch.tensor(MODEL["limits"]["node"]))
        e = e.minimum(torch.tensor(MODEL["limits"]["edge"]))
        p, q = net(n, e)
        wolf = p.softmax(-1) @ MEMBER
        vote = q.softmax(-1) * n[:, :, 0, None]
        pressure = vote.sum(1)
        # Shared scores for each candidate. No seat index, opponent style, seed or card.
        x = torch.cat(
            (
                n,
                e.sum(1),
                e.sum(2),
                e[:, 1],
                e[:, :, 1],
                wolf[:, :, None],
                pressure[:, :, None],
                vote[:, 1, :, None],
                n[:, :, 0].sum(1)[:, None, None].expand(-1, 10, 1) / 10,
            ),
            dim=-1,
        )
        mask = n[:, :, 0].bool()
        mask[:, 1] = False
        batches.append((x, mask, wolf))
    return tuple(torch.cat(z) for z in zip(*batches))


class Values(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.local = nn.Sequential(nn.Linear(width, 32), nn.ReLU(), nn.Linear(32, 16), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 2))

    def forward(self, x, mask):
        local = self.local(x)
        context = (local * mask.unsqueeze(-1)).sum(1, keepdim=True) / mask.sum(1)[:, None, None]
        return self.head(torch.cat((local, context.expand_as(local)), dim=-1))


def tensor(rows):
    x, mask, wolf = features(rows)
    reward = torch.zeros(len(rows), 10, 2)
    for k, d in enumerate(rows):
        for t, s, side, *_ in d["arms"]:
            reward[k, t, s] = REWARD[side]
    return x, mask, wolf, reward


def centered(a, m):
    valid = m[:, :, None]
    return (a - (a * valid).sum((1, 2))[:, None, None] / (2 * valid.sum(1)[:, None, :])) * valid


def loss(model, x, m, y):
    delta = centered(model(x, m) - y, m)
    return ((delta**2).sum((1, 2)) / (2 * m.sum(1))).mean()


def fit(data, dev, seed):
    x, m, _, y = data
    torch.manual_seed(seed)
    net = Values(x.size(-1))
    opt = torch.optim.AdamW(net.parameters(), lr=0.003)
    best, trace = float("inf"), []
    for epoch in range(15):
        for batch in torch.randperm(len(x)).split(128):
            opt.zero_grad()
            err = loss(net, x[batch], m[batch], y[batch])
            err.backward()
            opt.step()
        with torch.no_grad():
            cur = float(loss(net, dev[0], dev[1], dev[3]))
            trace.append(cur)
            if cur < best:
                best, weights = cur, deepcopy(net.state_dict())
    net.load_state_dict(weights)
    return net, trace


def audit(rows, models):
    x, m, wolf, r = tensor(rows)
    with torch.no_grad():
        pred = torch.stack([f(x, m) for f in models]).mean(0)
    decisions = pred.masked_fill(~m.unsqueeze(-1), -torch.inf).flatten(1).argmax(1)
    most = wolf.masked_fill(~m, -1).argmax(1)
    k = torch.arange(len(rows))
    methods = dict(
        original=2 * torch.tensor([d["baseline"] for d in rows]),
        wolf_quiet=2 * most,
        wolf_declare=2 * most + 1,
        learned=decisions,
        quiet=decisions // 2 * 2,
        declare=decisions // 2 * 2 + 1,
    )

    def summary(a):
        return dict(
            value=float(a.mean()),
            win=float((a == 1).double().mean()),
            draw=float((a == 0).double().mean()),
        )

    gains = {name: r.flatten(1)[k, indices].double().numpy() for name, indices in methods.items()}
    result = {name: summary(torch.from_numpy(a)) for name, a in gains.items()}
    rng = np.random.default_rng(860)
    # Paired deal bootstrap, stratified by variant; do not sample arms independently.
    groups = [np.array([i for i, d in enumerate(rows) if d["variant"] == v]) for v in "ABCF"]
    ci = {}
    for name in gains:
        diff = gains["learned"] - gains[name]
        sampled = sum(diff[rng.choice(g, (2000, len(g)))].sum(1) for g in groups) / len(rows)
        ci[name] = np.quantile(sampled, [0.025, 0.975]).tolist()
    return dict(
        games=len(rows),
        results=result,
        intervals=ci,
        declares=int((decisions % 2).sum()),
        changed=int((gains["quiet"] != gains["declare"]).sum()),
    )


def run(folder, out):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    groups = load(folder)
    print("loaded", [(k, len(v)) for k, v in groups.items()], flush=True)
    train, dev = (tensor(groups[k]) for k in ("train", "valid"))
    members, history = zip(*(fit(train, dev, seed) for seed in (861, 862, 863)))
    out.mkdir(exist_ok=True, parents=True)
    weights = [{k: v.tolist() for k, v in net.state_dict().items()} for net in members]
    (out / "policy.json").write_text(json.dumps(weights, separators=(",", ":")))
    report = {}
    for name, rows in groups.items():
        report[name] = dict(
            roots=len(rows),
            arms=sum(len(r["arms"]) for r in rows),
            variants=Counter(r["variant"] for r in rows),
        )
    for k in ("test", "external"):
        report[k]["audit"] = audit(groups[k], members)
        print(k, report[k]["audit"], flush=True)
    report["validation"] = history
    (out / "strategy.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    run(a.folder, a.out)
