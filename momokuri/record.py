"""Versioned command journals. Only the engine can construct a live or replay state."""

from dataclasses import dataclass
from hashlib import sha256
import json

from .claims import active_claims
from .events import Phase
from .session import Session, _event, public_log

from .adaptation import Trends, trends, validate
from ._policy import CHAMPION, policy
from .version import learning, skeptical, persuading, deliberating, planning, revising, judging, debating, coordinated, audited, advanced, discovery, integrated, legacy, modern, research

FORMAT = "momokuri-76.1"
PHASE68 = "momokuri-68.1"
PHASE64 = "momokuri-64.1"
PHASE60 = "momokuri-60.1"
PHASE56 = "momokuri-56.1"
PHASE53 = "momokuri-53.1"
PHASE50 = "momokuri-50.1"
PHASE47 = "momokuri-47.1"
PHASE43 = "momokuri-43.1"
PHASE41 = "momokuri-41.1"
PHASE40 = "momokuri-40.1"
PHASE38 = "momokuri-38.1"
PHASE34 = "momokuri-34.1"
PHASE33 = "momokuri-33.1"
PHASE30 = "momokuri-30.1"
PHASE29 = "momokuri-29.1"
PHASE21 = "momokuri-21.1"
PREVIOUS = "momokuri-15.1"
OLD = "momokuri-11.1"
_FIELDS = {
    "step": (), "end_day": (), "night": ("target",), "vote": ("target",),
    "whisper": ("text", "play", "fake_seer"),
    "nominate": ("target", "text", "trust"), "speak": ("text", "trust"),
    "claim": ("role", "night", "target", "is_wolf", "retract"),
    "argue": ("index",), "challenge": ("index",), "rebut": ("index",),
}
_MAX_ACTIONS = 4096


def _validate(command):
    if not isinstance(command, dict) or not isinstance(command.get("type"), str):
        raise ValueError("操作履歴を読み取れません。")
    fields = _FIELDS.get(command["type"])
    if fields is None or command.keys() - {"type", *fields}:
        raise ValueError("未対応の操作が含まれています。")
    for key in fields:
        value = command.get(key)
        if value is None:
            continue
        if key in ("text", "role", "play"):
            valid = isinstance(value, str) and len(value) <= 1024
        elif key in ("is_wolf", "retract"):
            valid = type(value) is bool
        else:
            valid = type(value) is int and 0 <= value <= _MAX_ACTIONS
        if not valid:
            raise ValueError("操作の値が正しくありません。")


def _checksum(data):
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(body.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class _Frame:
    day: int
    phase: Phase
    round: int
    minutes: int
    alive: tuple[int, ...]
    events: int
    private: tuple[int, ...]


class Record:
    """A session, its accepted inputs and compact bookmarks into append-only logs."""

    def __init__(self, *, variant, seed, human, requested=None, samples=4, version=FORMAT, history=None):
        if type(seed) is not int or not 0 <= seed <= 0xffffffff:
            raise ValueError("シードの値が正しくありません。")
        if type(samples) is not int or not 1 <= samples <= 4:
            raise ValueError("ブラウザ版の試行数が正しくありません。")
        if not isinstance(variant, str) or (requested is not None and not isinstance(requested, str)):
            raise ValueError("村の設定を読み取れません。")
        self.setup = dict(variant=variant, seed=seed, human=human, requested=requested, samples=samples)
        self._trends = None
        if version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34) and variant == "F":
            self._trends = Trends(validate([] if history is None else history))
        elif history is not None:
            raise ValueError("この対局に戦術履歴は指定できません。")
        self.version = version
        self.session = self._run(Session, **self.setup)
        if self._trends:
            self.setup["history"] = [list(row) for row in self._trends.rows]
        self._actions = []
        self._frames = []
        self._chapters = []
        self._roles = [dict(self.session.game.view(i).known_roles) for i in range(10)]
        self._mark()

    def _run(self, function, *args, **kwargs):
        current = modern.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33, PHASE30, PHASE29, PHASE21))
        rules = advanced.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33, PHASE30, PHASE29))
        explore = discovery.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33, PHASE30))
        trained = policy.set(CHAMPION if self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33) else None)
        explore_orders = research.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38))
        minds = integrated.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40))
        audit = audited.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41))
        coordination = coordinated.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43))
        debate = debating.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47))
        judgment = judging.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50))
        revision = revising.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53))
        strategy = planning.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56))
        reflection = deliberating.set(self.version in (FORMAT, PHASE68, PHASE64, PHASE60))
        audience = persuading.set(self.version in (FORMAT, PHASE68, PHASE64))
        motives = skeptical.set(self.version in (FORMAT, PHASE68))
        calibration = learning.set(self.version == FORMAT)
        prior = trends.set(self._trends)
        token = legacy.set(self.version == OLD)
        try:
            return function(*args, **kwargs)
        finally:
            learning.reset(calibration)
            skeptical.reset(motives)
            persuading.reset(audience)
            deliberating.reset(reflection)
            planning.reset(strategy)
            revising.reset(revision)
            judging.reset(judgment)
            debating.reset(debate)
            coordinated.reset(coordination)
            audited.reset(audit)
            integrated.reset(minds)
            research.reset(explore_orders)
            trends.reset(prior)
            policy.reset(trained)
            discovery.reset(explore)
            advanced.reset(rules)
            legacy.reset(token)
            modern.reset(current)

    def _mark(self):
        g = self.session.game
        view = g.view()
        frame = _Frame(g.day, g.phase, g.round, g.minutes, tuple(sorted(g.alive)), len(view.events),
                       tuple(len(g.view(i).private) for i in range(10)))
        # Do not expose an early secret vote or a pause as a visible replay step.
        if self._frames and self._frames[-1] == frame:
            return
        if not self._frames or (frame.day, frame.phase, frame.round) != (
                self._frames[-1].day, self._frames[-1].phase, self._frames[-1].round):
            self._chapters.append({"index": len(self._frames), "day": frame.day,
                                   "phase": frame.phase, "round": frame.round})
        self._frames.append(frame)

    def act(self, command):
        if isinstance(command, dict) and command.get("type") == "pov":
            self._run(self.session.act, command)
            return
        _validate(command)
        if len(self._actions) >= _MAX_ACTIONS:
            raise ValueError("対局の記録上限です。")
        self._run(self.session.act, command)
        self._actions.append(dict(command))
        self._mark()

    def _position(self):
        f = self._frames[-1]
        # Even the number of hidden actions per seat would identify special roles.
        public = [_event(e) for e in self.session.game.view().events]
        return [f.day, f.phase, f.round, f.minutes, f.events, list(f.alive), _checksum(public)]

    def export(self):
        """This record is private. It includes the seed and the player's own whispers."""
        setup = self.setup.copy()
        if self._trends:
            setup["history"] = [list(row) for row in self._trends.rows]
        data = dict(format=self.version, setup=setup, actions=[a.copy() for a in self._actions],
                    pov=self.session.pov, position=self._position())
        return dict(data, checksum=_checksum(data))

    @classmethod
    def restore(cls, data, progress=None):
        """Validate first and play into a fresh session. Never trust imported state fields."""
        if not isinstance(data, dict) or data.get("format") not in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34, PHASE33, PHASE30, PHASE29, PHASE21, PREVIOUS, OLD):
            raise ValueError("このバージョンの対局記録を選んでください。")
        if (data.keys() != {"format", "setup", "actions", "pov", "position", "checksum"}
                or not isinstance(data["setup"], dict)
                or data["setup"].keys() != ({"variant", "seed", "human", "requested", "samples"}
                    | ({"history"} if data["format"] in (FORMAT, PHASE68, PHASE64, PHASE60, PHASE56, PHASE53, PHASE50, PHASE47, PHASE43, PHASE41, PHASE40, PHASE38, PHASE34) and data["setup"].get("variant") == "F" else set()))
                or ("history" in data["setup"] and not isinstance(data["setup"]["history"], list))
                or not isinstance(data["actions"], list) or len(data["actions"]) > _MAX_ACTIONS
                or _checksum({k: v for k, v in data.items() if k != "checksum"}) != data["checksum"]):
            raise ValueError("記録が破損しています。元のファイルを確認してください。")
        for command in data["actions"]:
            _validate(command)
        result = cls(**data["setup"], version=data["format"])
        count = len(data["actions"])
        for i, command in enumerate(data["actions"]):
            if progress:
                progress(i, count)
            result.act(command)
        pov = data["pov"]
        if pov is not None and type(pov) is not int:
            raise ValueError("視点を読み取れません。")
        if result.session.pov != pov:
            result.act({"type": "pov", "seat": pov})
        if data["position"] != result._position():
            raise ValueError("元の盤面を再現できません。保存時と同じ版で開いてください。")
        return result

    def frame(self, index, seat=None, reveal=False):
        """Read only the requested prefix, after the result is already known."""
        g = self.session.game
        if g.outcome is None:
            raise ValueError("リプレイは終局後に利用できます。")
        if type(reveal) is not bool or type(index) is not int or not 0 <= index < len(self._frames):
            raise ValueError("リプレイの範囲外です。")
        view = g.view(seat)
        f = self._frames[index]
        events = view.events[:f.events]
        private = view.private[:f.private[seat]] if seat is not None else ()
        claims = active_claims(events)
        ended = f.phase is Phase.ENDED
        known = dict(view.known_roles) if reveal or ended else self._roles[seat] if seat is not None else {}
        return dict(variant=g.variant, day=f.day, phase=f.phase, round=f.round, minutes=f.minutes,
                    alive=list(f.alive), human=None, pov=seat, roles=[known.get(i) for i in range(10)],
                    claims=[claims.get(i) for i in range(10)], events=public_log(events, self.session.human),
                    private=[_event(e) for e in private], need=None, targets=[], own_vote=None,
                    outcome=({"side": g.outcome.side, "winners": sorted(g.outcome.winners)} if ended else None),
                    review=None, replay=dict(index=index, last=len(self._frames)-1,
                                             chapters=[c.copy() for c in self._chapters],
                                             reveal=reveal))
