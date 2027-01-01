"""Run a reproducible game from private observations and public discussion."""

from collections.abc import Callable
from random import Random

from .events import Ballot, Phase, Speech, Tactic, View, Whisper
from .claims import records
from ._council import address
from .roles import Role
from .game import Game
from ._hunt import joint_attack, shared_attack
from .version import advanced, coordinated
from .rebuttal import propose_rebuttal
from .strategy import Decision, Move, decide
from .talk import propose_claim, propose_plan, reaction


def _discuss(game: Game, seed: int) -> None:
    order = sorted(game.alive)
    Random(f"speakers:{seed}:{game.day}").shuffle(order)
    reacted = False

    def respond(actor):
        nonlocal reacted
        reply = propose_rebuttal(game.view(actor))
        if reply is None:
            return
        game.rebut(actor, reply)
        # The public reaction is commentary, never another accusation.
        # Leave room for claims and other replies near the end of the day.
        if not reacted and game.minutes >= 120:
            for listener in order:
                comment = reaction(game.view(listener))
                if comment:
                    game.speak(listener, comment[0], trust=comment[1])
                    reacted = True
                    break

    # Finish a round of claims before responding. A nomination may prompt
    # another disclosure. Every accepted message consumes the game's clock.
    address(game, order, opening=True)
    while game.phase is Phase.DAY:
        before = game.minutes
        for seat in order:
            claim = propose_claim(game.view(seat), seed=seed)
            if claim is not None:
                game.claim(seat, claim)
                if game.phase is not Phase.DAY:
                    return
        if game.minutes != before:
            continue
        if address(game, order, opening=False):
            continue
        for seat in order:
            respond(seat)
            if game.phase is not Phase.DAY:
                return
        for seat in order:
            plan = propose_plan(game.view(seat))
            if plan is not None:
                if plan.reason:
                    game.challenge(seat, plan.reason, recall=True)
                else:
                    game.nominate(seat, plan.target, plan.text, trust=plan.trust, cites=plan.cites)
                if game.phase is Phase.DAY:
                    respond(plan.target)
                if game.phase is not Phase.DAY:
                    return
        if game.minutes == before:
            return


def _agreement(view: View, pack: set[int], seed: int) -> tuple[Tactic | None, str]:
    """Make one optional arrangement, without an extra public howl or changing cover RNG."""
    if len(pack) != 2 or len(view.alive) < 7:
        return None, ""
    if any(isinstance(e, Whisper) and e.play for e in view.private):
        return None, ""
    if any(isinstance(e, Speech) and e.actor in pack and e.nomination in pack for e in view.events):
        return None, ""
    roll = Random(f"lines:{seed}:{view.day}").random()
    if advanced.get() and view.day > 1:
        last = next((dict(e.votes) for e in reversed(view.events) if isinstance(e, Ballot)), {})
        danger = max(sum(i not in pack and t == w for i, t in last.items()) for w in pack)
        ledger = records(view.events)
        stories = [c for i in pack for c in ledger.get(i, ())]
        if danger >= 2 or any(c.target in pack or (c.is_wolf and c.target in view.alive)
                              for c in stories):
            return None, " 形だけの対立はやめて、票の集まり方を見よう。"
        if danger or stories:
            # A full quarrel makes a vulnerable or claimed wolf too visible.
            return Tactic.DISTANCE, " 片方だけ軽く疑おう。票が向いたら無理に続けないで。"

    if roll < 0.30:
        return Tactic.DISTANCE, " 余裕があれば片方だけ相方を疑って、距離を取ろう。"
    if roll < 0.60:
        return Tactic.FEUD, " 危なくなければ明日はお互いを疑うふりをしよう。票は別に。"
    return None, ""


def _attack(game: Game, attacks: dict[int, Decision], seed: int, talk: bool) -> int:
    """Only wolves submit attacks. Compare just the choices they disclose."""
    leader = min(attacks)
    first = attacks[leader].target
    if not talk:
        return first
    play, message = _agreement(game.view(leader), set(attacks), seed)
    if game.day == 1:
        rng = Random(f"plan:{seed}")
        bluffer = rng.choice(sorted(attacks)) if rng.random() < 0.75 else None
        plan = ("今回は2人とも潜伏しよう。" if bluffer is None
                else f"席{bluffer}が占いを騙って、もう1人は潜伏しよう。")
        if advanced.get():
            message += " 票が集まったら、ほかの人も挙げている候補に合わせよう。"
        game.whisper(leader, plan + message, fake_seer=bluffer, play=play)
        return first

    pair = advanced.get() and len(attacks) == 2
    joint = joint_attack(attacks, seed, game.day) if pair and not coordinated.get() else None
    shortlists = {}
    for actor, proposal in attacks.items():
        picks = [option.target for option in proposal.ranking[:2]]
        shortlists[actor] = picks
        backup = f" 次点は席{picks[1]}。" if len(picks) == 2 else ""
        line = f"席{picks[0]}を噛みたい。{backup}"
        if advanced.get():
            reasons = [a.reason for a in proposal.adjustments if a.target == picks[0] and a.code in ("hunt", "counter_raid")]
            line += "".join(reasons)
            if pair and coordinated.get() and len(shortlists) == 2:
                joint = shared_attack(shortlists, seed, game.day)
            if actor != leader and joint is not None:
                line += f" 2人の候補を比べて席{joint}に決めよう。"
        if actor == leader:
            game.whisper(actor, line + message, play=play)
        else:
            game.whisper(actor, line)
    # A lone wolf keeps up the second howl. Otherwise the public count would
    # reveal exactly when the first wolf was executed, even after a revival.
    if len(attacks) == 1:
        game.whisper(leader, f"今夜は席{first}に決めた。")
    if joint is not None:
        return joint
    # Earlier journals gave the leader the last word.
    return next((i for i in shortlists[leader]
                 if all(i in picks for picks in shortlists.values())), first)


def play(
    variant: str, *, seed: int = 31, samples: int = 8, talk: bool = True,
    observe: Callable[[View, Decision], None] | None = None,
    choose: Callable[..., Decision | None] = decide,
) -> Game:
    """Return the finished game. The optional observer receives private data."""
    game = Game(variant, seed=seed)
    talk_seed = Random(f"talk:{variant}:{seed}").getrandbits(64)
    for _ in range(200):
        if game.phase is Phase.DAY:
            if talk:
                _discuss(game, talk_seed)
            if game.phase is Phase.DAY:
                game.open_voting()

        # Collect the whole ballot or night before committing any orders. Key
        # the decision stream by turn so extra dialogue never shifts the RNG.
        orders = {move: {} for move in Move}
        for seat in sorted(game.alive):
            view = game.view(seat)
            key = f"move:{variant}:{seed}:{view.day}:{view.phase}:{view.round}:{seat}"
            choice = choose(view, seed=Random(key).getrandbits(64), samples=samples)
            if choice is not None:
                orders[choice.kind][seat] = choice
                if observe is not None:
                    observe(view, choice)

        if game.phase is Phase.NIGHT:
            game.resolve_night(
                attack=_attack(game, orders[Move.ATTACK], talk_seed, talk),
                divinations={i: d.target for i, d in orders[Move.DIVINE].items()},
                guards={i: d.target for i, d in orders[Move.GUARD].items()},
                revive=next((d.target for d in orders[Move.REVIVE].values()), None),
                depart=any(d.target is not None for d in orders[Move.DEPART].values()),
            )
        else:
            votes = orders[Move.VOTE]
            if votes.keys() != game.alive:
                raise RuntimeError("全生存者の投票がそろっていません")
            for voter, choice in votes.items():
                game.vote(voter, choice.target, memory=choice.memory)
        if game.phase is Phase.ENDED:
            return game
    raise RuntimeError("夜と投票の合計が200回に達しても決着しませんでした")
