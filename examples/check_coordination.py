"""Compare simulated and actual ballots at the F44084 audit checkpoint."""
from collections import Counter
from random import Random

from momokuri import Claim, Role
from momokuri._forecast import Forecast, Signals
from momokuri.events import Ballot, Phase
from momokuri.inference import infer
from momokuri.record import FORMAT, PHASE41, Record


def check(version, retract, trials=2048):
    record = Record(variant="F", seed=44084, human=None, samples=4, version=version)
    game = record.session.game
    while len(game.view().events) < 22:
        record.act({"type": "step"})
    if retract:
        game.claim(8, Claim(Role.MEDIUM, retract=True))
    else:
        game.speak(8, "ちょっと待って。")
    while game.phase == Phase.DAY:
        record.act({"type": "step"})
    view = game.view(8)
    belief = record._run(infer, view)
    signals = record._run(Signals.from_view, view)
    rng = Random(1)
    predicted = Counter()
    for _ in range(trials):
        sim = Forecast(view, belief.sample(rng), rng.getrandbits(64), signals=signals)
        sim.ballot(1, 0)
        predicted[sim.executed] += 1
    record.act({"type": "step"})
    ballot = next(e for e in game.view().events if isinstance(e, Ballot))
    return dict(predicted), ballot


if __name__ == "__main__":
    for version in (PHASE41, FORMAT):
        for retract in (False, True):
            print(version, retract, check(version, retract), flush=True)
