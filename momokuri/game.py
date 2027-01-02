"""Synchronous, deterministic game controller. Seat zero is the first victim."""

from collections import Counter
from collections.abc import Mapping
from random import Random

from .claims import active_claims, render
from .events import (
    Ability, Action, Argument, Ballot, Claim, Dawn, Dialogue, Howl, Phase, ReasonKind, Rebuttal, RebuttalKind,
    Silence, Speech, Tactic, View, VoteMemory, VoteReason, Whisper,
)
from .memory import preface
from .night import NightReport, Rules, resolve
from .outcome import Outcome, evaluate
from .rebuttal import replies, speeches
from .roles import Role, deal, validate_roster
from .votes import describe, vote_reasons


class Game:
    """Trusted controller. A player or AI should receive only view(seat)."""

    def __init__(
        self,
        variant: str,
        *,
        seed: int | None = None,
        requested: Role | None = None,
        seat: int = 1,
        rules: Rules = Rules(),
        roles: tuple[Role, ...] | None = None,
    ) -> None:
        if not isinstance(rules, Rules):
            raise ValueError("expected a Rules instance")
        # Keep public ordering independent from private draws and revival rolls.
        self._night_rng = Random(None if seed is None else f"night:{seed}")
        self._display_rng = Random(None if seed is None else f"display:{seed}")
        self.rules = rules
        self.variant = variant
        if roles is None:
            roles = deal(variant, Random(seed), requested=requested, seat=seat, spy_rate=rules.spy_rate)
        else:
            if requested is not None or type(seat) is not int or seat != 1:
                raise ValueError("cannot combine a fixed roster with a role request")
            validate_roster(variant, roles)
        self.roles = roles
        self.alive = frozenset(range(len(roles)))
        self.departed: frozenset[int] = frozenset()
        self.phase = Phase.NIGHT
        self.day = 1
        self.minutes = self.round = 0
        self.outcome: Outcome | None = None
        self.reports: list[NightReport] = []
        self._events: list[Dawn | Ballot | Speech | Silence | Howl] = []
        self._private: list[list[Action | Whisper]] = [[] for _ in roles]
        self._memory: list[list[VoteMemory]] = [[] for _ in roles]
        self._votes: dict[int, int] = {}
        self._silent: set[int] = set()
        self._executed: int | None = None

    def view(self, seat: int | None = None) -> View:
        """An immutable public or seat-specific snapshot, with roles revealed at end."""
        if seat is not None and (type(seat) is not int or seat not in range(len(self.roles))):
            raise ValueError("invalid seat")
        own = self.roles[seat] if seat is not None else None
        known = tuple(
            (i, role) for i, role in enumerate(self.roles)
            if self.outcome is not None or i == seat
            or (own in (Role.WOLF, Role.SPY) and role is Role.WOLF)
            or (own is Role.SLAVE and role is Role.NOBLE)
        )
        return View(
            self.variant, self.day, self.phase, self.alive, self.minutes, self.round,
            tuple(self._events), seat, known,
            tuple(self._private[seat]) if seat is not None else (),
            self._votes.get(seat) if seat is not None else None,
            seat in self._silent if seat is not None else False, self.outcome, self.rules,
            tuple(self._memory[seat]) if seat is not None else (),
        )

    def _require(self, *phases: Phase) -> None:
        if self.phase not in phases:
            raise ValueError(f"action not available in phase {self.phase}")

    def _living(self, seat: int) -> None:
        if type(seat) is not int or seat not in self.alive:
            raise ValueError("expected a living seat")

    def _finish(self, *, draw: bool = False) -> bool:
        self.outcome = evaluate(self.roles, self.alive, self.departed, draw=draw)
        if self.outcome is None:
            return False
        self.phase = Phase.ENDED
        return True

    def _tell_wolves(self, message: Action | Whisper) -> None:
        for i in self.alive:
            if self.roles[i] is Role.WOLF:
                self._private[i].append(message)

    def whisper(
        self, actor: int, text: str, *, fake_seer: int | None = None, play: Tactic | None = None,
    ) -> None:
        self._require(Phase.NIGHT)
        self._living(actor)
        if self.roles[actor] is not Role.WOLF or not isinstance(text, str) or not text.strip():
            raise ValueError("a wolf whisper needs a living wolf and non-empty text")
        if fake_seer is not None:
            self._living(fake_seer)
            if self.roles[fake_seer] is not Role.WOLF or self.day != 1:
                raise ValueError("the seer bluff is assigned to a wolf on the first night")
        if play is not None:
            if (not isinstance(play, Tactic) or play not in (Tactic.DISTANCE, Tactic.FEUD)
                    or sum(self.roles[i] is Role.WOLF for i in self.alive) != 2):
                raise ValueError("a joint play requires two living wolves and a valid tactic")
            if any(isinstance(e, Whisper) and e.night == self.day and e.play
                   for e in self._private[actor]):
                raise ValueError("a joint play has already been agreed for this night")
        self._tell_wolves(Whisper(self.day, actor, text, fake_seer, play))
        self._events.append(Howl(self.day))

    def resolve_night(
        self,
        *,
        attack: int | None = None,
        divinations: Mapping[int, int] | None = None,
        guards: Mapping[int, int] | None = None,
        revive: int | None = None,
        depart: bool = False,
    ) -> None:
        """Accept one complete set of secret orders from the controller.

        The two wolves share one attack. An invalid order changes no game state.
        """
        self._require(Phase.NIGHT)
        report = resolve(
            self.roles, self.alive, self.day, self.rules, self._night_rng,
            attack=attack, divinations=divinations, guards=guards, revive=revive, depart=depart,
        )
        self.reports.append(report)
        self._tell_wolves(Action(self.day, Ability.ATTACK, report.attack))
        for seer, target in report.divinations:
            self._private[seer].append(
                Action(self.day, Ability.DIVINE, target, self.roles[target] is Role.WOLF)
            )
        for hunter, target in report.guards:
            self._private[hunter].append(Action(self.day, Ability.GUARD, target))
        if revive is not None:
            self._private[self.roles.index(Role.MAGICIAN)].append(
                Action(self.day, Ability.REVIVE, revive)
            )
        if self._executed is not None and Role.MEDIUM in self.roles:
            medium = self.roles.index(Role.MEDIUM)
            if medium in self.alive:
                self._private[medium].append(
                    Action(self.day, Ability.MEDIUM, self._executed,
                           self.roles[self._executed] is Role.WOLF)
                )
        self._executed = None

        missing = [i for i, _ in report.deaths]
        if report.departed is not None:
            spy = report.departed
            self._private[spy].append(Action(self.day, Ability.DEPART, spy))
            self.departed |= {spy}
            missing.append(spy)
        self.alive -= set(missing)
        if report.revived is not None:
            self.alive |= {report.revived}
        self.day += 1
        missing.sort()
        self._display_rng.shuffle(missing)
        self._events.append(Dawn(self.day, tuple(missing), report.revived))
        # No transient victory between a death, a departure and a revival.
        if not self._finish():
            self.phase = Phase.DAY
            self.minutes = 720
            self.round = 1

    def claim(self, actor: int, claim: Claim) -> None:
        """Anyone can claim any role. Validation does not inspect their card."""
        self._require(Phase.DAY)
        self._living(actor)
        if not isinstance(claim, Claim):
            raise ValueError("expected a Claim")
        if claim.retract and active_claims(self._events).get(actor) is not claim.role:
            raise ValueError("can only withdraw an active claim")
        if claim.target == actor or (claim.night is not None and claim.night >= self.day):
            raise ValueError("a report must concern another seat and a completed night")
        self._say(actor, render(claim), claim=claim)

    def nominate(
        self, actor: int, target: int, text: str, *, trust: int | None = None,
        cites: tuple[int, int] | None = None,
    ) -> None:
        """A public suggestion, independent of the actual secret vote."""
        self._living(target)
        if actor == target:
            raise ValueError("cannot nominate yourself")
        if cites is not None:
            if (not isinstance(cites, tuple) or len(cites) != 2
                    or any(type(n) is not int or n < 1 for n in cites)):
                raise ValueError("expected a day and speech number")
            day, number = cites
            earlier = speeches(self._events, day)
            if (number > len(earlier) or earlier[number - 1].actor != target
                    or earlier[number - 1].nomination is None):
                raise ValueError("expected an earlier proposal by the named seat")
        self._say(actor, text, nomination=target, trust=trust, cites=cites)

    def challenge(self, actor: int, reason: VoteReason, *, recall: bool = False) -> None:
        """Cite a verifiable past ballot. The speaker may still be bluffing."""
        self._require(Phase.DAY)
        self._living(actor)
        if (not isinstance(reason, VoteReason) or not isinstance(reason.kind, ReasonKind)
                or any(type(i) is not int for i in (reason.actor, reason.day, reason.round, reason.target))
                or (reason.other is not None and type(reason.other) is not int)
                or reason.actor == actor or reason not in vote_reasons(self._events)):
            raise ValueError("expected a public vote reason about another seat")
        self._living(reason.actor)
        lead = preface(self.view(actor), reason.actor) if recall else ""
        self._say(actor, lead + describe(reason, self._events), nomination=reason.actor, reason=reason)

    def rebut(self, actor: int, rebuttal: Rebuttal, *, recall: bool = False) -> None:
        """Only the challenged seat can answer, citing the public log as it stands."""
        self._require(Phase.DAY)
        self._living(actor)
        if (not isinstance(rebuttal, Rebuttal) or not isinstance(rebuttal.kind, RebuttalKind)
                or type(rebuttal.reply_to) is not int
                or any(n is not None and type(n) is not int
                       for n in (rebuttal.source, rebuttal.round))):
            raise ValueError("invalid rebuttal")
        text = replies(self.view(), actor).get(rebuttal)
        if text is None:
            raise ValueError("expected an unanswered accusation and a matching public citation")
        challenge = speeches(self._events, self.day)[rebuttal.reply_to - 1].reason
        if recall and challenge and rebuttal.kind is RebuttalKind.CHANGE:
            note = next((m for m in self._memory[actor] if m.day == challenge.day
                         and m.round == challenge.round and m.target == challenge.target), None)
            if note:
                text = f"席{note.target}に入れたのは確かだよ。" + note.account
        self._say(actor, text, rebuttal=rebuttal)

    def speak(self, actor: int, text: str, *, trust: int | None = None) -> None:
        self._say(actor, text, trust=trust)

    def _say(
        self, actor: int, text: str, *, claim: Claim | None = None,
        nomination: int | None = None, reason: VoteReason | None = None,
        rebuttal: Rebuttal | None = None, trust: int | None = None,
        cites: tuple[int, int] | None = None, dialogue: Dialogue | None = None, argument: Argument | None = None,
    ) -> None:
        self._require(Phase.DAY)
        self._living(actor)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty speech")
        if trust is not None and (type(trust) is not int or trust in (actor, nomination)
                                  or trust not in active_claims(self._events)):
            raise ValueError("an endorsement must name another claimant outside the nomination")
        text = text.strip()
        cost = min(60, 15 * ((len(text) + 19) // 20), self.minutes)
        self._events.append(Speech(self.day, actor, text, cost, claim, nomination, reason, rebuttal,
                                   trust, cites, dialogue, argument))
        self._elapse(cost)

    def silence(self, actor: int) -> None:
        """A strict majority asking to skip advances the clock by two hours."""
        self._require(Phase.DAY)
        self._living(actor)
        if actor in self._silent:
            raise ValueError("already requested silence")
        self._silent.add(actor)
        if len(self._silent) * 2 > len(self.alive):
            self._silent.clear()
            self._events.append(Silence(self.day))
            self._elapse(120)

    def _elapse(self, minutes: int) -> None:
        self.minutes = max(0, self.minutes - minutes)
        if not self.minutes:
            self.open_voting()

    def open_voting(self) -> None:
        """Stop discussion without discarding early votes."""
        self._require(Phase.DAY)
        self.minutes = 0
        self._silent.clear()
        self.phase = Phase.VOTING

    def vote(self, voter: int, target: int, *, memory: VoteMemory | None = None) -> None:
        self._require(Phase.DAY, Phase.VOTING)
        self._living(voter)
        self._living(target)
        if voter == target or voter in self._votes:
            raise ValueError("no self vote or duplicate vote")
        if memory is not None:
            if (memory.day, memory.round, memory.target) != (self.day, self.round, target):
                raise ValueError("vote memory does not match ballot")
            self._memory[voter].append(memory)
        self._votes[voter] = target
        if len(self._votes) < len(self.alive):
            return
        if self.phase is Phase.DAY:
            self.open_voting()
        counts = Counter(self._votes.values())
        high = max(counts.values())
        leaders = [i for i, n in counts.items() if n == high]
        executed = leaders[0] if len(leaders) == 1 else None
        self._events.append(Ballot(self.day, self.round, tuple(sorted(self._votes.items())), executed))
        self._votes.clear()
        if executed is None:
            if self.round == 4:
                self._finish(draw=True)
            else:
                self.round += 1
            return
        self.alive -= {executed}
        self._executed = executed
        self.round = 0
        if not self._finish():
            self.phase = Phase.NIGHT
