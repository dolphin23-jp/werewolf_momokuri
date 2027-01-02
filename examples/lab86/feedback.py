"""Learn an evaluator's preferences. This estimates preferences, not win probabilities."""

import argparse
from collections import Counter
import json
from math import exp
from pathlib import Path

VERSION = "momokuri-eval-86.1"
FIELDS = (
    "public_wolf",
    "adjusted_wolf",
    "pressure",
    "black",
    "white",
    "calls",
    "past_votes",
    "seer",
    "medium",
    "claim",
    "first",
)
KINDS = ("quiet", "declare", "other", "undecided")


def load(queue, raw):
    if raw["format"] != VERSION or raw["queue"] != queue["id"]:
        raise ValueError("wrong study or version")
    by_key = {d["key"]: d for d in queue["cases"]}
    rows = []
    seen = set()
    for a in raw["answers"]:
        key = a["key"]
        if key in seen or key not in by_key:
            raise ValueError("duplicate or unknown case")
        seen.add(key)
        d = by_key[key]
        if (
            type(a["target"]) != int
            or str(a["target"]) not in d["pref"]
            and a["target"] != -1
            or type(a["confidence"]) != int
            or a["confidence"] not in (1, 2, 3)
            or a["mode"] not in KINDS
            or type(a["blind"]) != bool
            or type(a["exclude"]) != bool
        ):
            raise ValueError("invalid feedback")
        if a["blind"] and not a["exclude"] and a["target"] != -1:
            rows.append((d, a))
    return rows


def dot(w, x):
    return sum(a * b for a, b in zip(w, x, strict=True))


def learn(rows):
    # Multinomial choice for a vote; separate binary decision to announce it.
    # Full-batch ridge gradients shared with the offline viewer.
    vote = [0.0] * len(FIELDS)
    declare = [0.0] * (len(FIELDS) + 1)
    for _ in range(60):
        vg, dg = [0.0] * len(vote), [0.0] * len(declare)
        vm = dm = 0
        for d, a in rows:
            pref = d["pref"]
            t = str(a["target"])
            weight = a["confidence"]
            mass = {i: exp(dot(vote, x)) for i, x in pref.items()}
            total = sum(mass.values())
            for i, x in pref.items():
                for j, val in enumerate(x):
                    vg[j] += weight * ((i == t) - mass[i] / total) * val
            vm += weight
            if a["mode"] in ("declare", "quiet"):
                row = [1.0, *pref[t]]
                error = (a["mode"] == "declare") - 1 / (1 + exp(-dot(declare, row)))
                for j, val in enumerate(row):
                    dg[j] += weight * error * val
                dm += weight
        for w, grad, n in ((vote, vg, vm), (declare, dg, dm)):
            for j, g in enumerate(grad):
                w[j] += 0.35 * (g / max(1, n) - 0.20 * w[j])
    return dict(
        vote=vote,
        declare=declare,
        used=len(rows),
        voiced=sum(a["mode"] in ("declare", "quiet") for d, a in rows),
    )


def predict(pref, model):
    target = max(pref, key=lambda i: dot(model["vote"], pref[i]))
    return int(target), dot(model["declare"], [1.0, *pref[target]]) >= 0


def fit(queue, raw, include=()):
    rows = []
    answered = []
    reactions = {}
    # Always refit from the source responses, so a removed rating is removable.
    for batch, ratings in [(queue, raw), *include]:
        rows.extend(load(batch, ratings))
        samples = {d["key"]: d.get("sample", "unknown") for d in batch["cases"]}
        for a in ratings["answers"]:
            key = a["key"]
            if key in answered:
                raise ValueError("case appears in multiple rounds")
            answered.append(key)
            # Post-reveal diagnostics are never choice labels.
            for pair, label in a.get("reactions", {}).items():
                if label:
                    reactions.setdefault(samples[key], {}).setdefault(pair, Counter())[label] += 1
    if not rows:
        raise ValueError("no eligible blind choices")
    model = learn(rows)
    checks = []
    if len(rows) > 1:
        for i, (d, a) in enumerate(rows):
            held = learn(rows[:i] + rows[i + 1 :])
            target, _ = predict(d["pref"], held)
            checks.append(dict(key=d["key"], predicted=target, observed=a["target"]))
    return dict(
        format=VERSION,
        source=queue["id"],
        fields=FIELDS,
        model=model,
        answered=answered,
        excluded=len(answered) - len(rows),
        leave_one_out=checks,
        reactions=reactions,
        sources=[q["id"] for q, _ in [(queue, raw), *include]],
        prior_predictions=[
            dict(key=d["key"], predicted=d["mentor"], observed=a["target"], sample=d["sample"])
            for d, a in rows
            if "mentor" in d
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("queue", type=Path)
    p.add_argument("ratings", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--include",
        type=Path,
        nargs=2,
        action="append",
        default=[],
        metavar=("QUEUE", "RATINGS"),
        help="include another round; repeat as needed",
    )
    a = p.parse_args()
    data = fit(
        json.loads(a.queue.read_text()),
        json.loads(a.ratings.read_text()),
        [(json.loads(q.read_text()), json.loads(r.read_text())) for q, r in a.include],
    )
    a.output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print("eligible", data["model"]["used"], "excluded", data["excluded"])
