"""Count first-day structured objections and the proposing AI's response."""
from collections import Counter

from momokuri.events import Phase
from momokuri.positions import ledger
from momokuri.record import Record


def sample(variant, seed):
    r = Record(variant=variant, human=1, requested="villager", seed=seed, samples=1)
    r.act(dict(type="step"))
    s = r.session
    while s.game.phase == Phase.DAY and not s._done:
        r.act(dict(type="step"))
    speeches = ledger(s.game.view().events, 2).speeches
    counts = Counter()
    for n, e in enumerate(speeches, 1):
        if not e.argument or e.argument.kind != "challenge":
            continue
        ref = e.argument.reply_to
        speaker = speeches[ref-1].actor
        reply = next((x.argument.kind for x in speeches[n:] if x.actor == speaker and x.argument
                      and x.argument.reply_to == ref and x.argument.kind in ("defend", "concede")), None)
        counts[reply or "unanswered"] += 1
    return counts


if __name__ == "__main__":
    for v in "ABCF":
        print(v, sum((sample(v, seed) for seed in range(5)), Counter()), flush=True)
