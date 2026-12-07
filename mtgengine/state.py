"""Plain state containers shared by the engine, agents and tutor."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Optional


class IllegalAction(Exception):
    """Raised by the judge when a requested action breaks the rules."""

    def __init__(self, msg: str, rule: str = ""):
        super().__init__(msg)
        self.rule = rule


class GameOver(Exception):
    pass


class Obj:
    """A game object: a card, a token, or a spell on the stack."""
    __slots__ = ("id", "d", "owner", "controller", "zone", "tapped", "damage", "counters",
                 "entered_turn", "attached_to", "is_token", "is_commander", "ts", "dt_damage",
                 "x_value", "used_loyalty", "kicked", "held", "last_host", "flashed")

    def __init__(self, oid: int, d, owner: "Player", token: bool = False):
        self.id = oid
        self.d = d
        self.owner = owner
        self.controller = owner
        self.zone = "library"
        self.tapped = False
        self.damage = 0
        self.counters: Counter = Counter()
        self.entered_turn = -1
        self.attached_to: Optional["Obj"] = None
        self.is_token = token
        self.is_commander = False
        self.ts = 0
        self.dt_damage = False       # dealt damage by a deathtouch source this turn
        self.x_value = 0
        self.used_loyalty = False
        self.kicked = False
        self.last_host = None        # what an Aura/Equipment was attached to when that left play
        self.flashed = False         # cast with flashback: exile instead of graveyard
        self.held = []               # cards exiled "until this leaves the battlefield"

    @property
    def name(self):
        return self.d.name

    def __repr__(self):
        return f"<{self.d.name}#{self.id}@{self.zone}>"


class Player:
    def __init__(self, idx: int, name: str, agent=None):
        self.idx = idx
        self.name = name
        self.agent = agent
        self.life = 40
        self.library: list[Obj] = []
        self.hand: list[Obj] = []
        self.graveyard: list[Obj] = []
        self.command: list[Obj] = []
        self.pool: Counter = Counter()
        self.land_drops = 0
        self.lost = False
        self.lost_reason = ""
        self.poison = 0
        self.cmd_damage: Counter = Counter()     # commander obj id -> damage received
        self.cmd_casts: Counter = Counter()
        self.identity: set = set()
        self.drew_empty = False
        self.deck_name = ""
        self.strategy = ""
        self.archetype = ""
        self.spells_cast = 0
        self.mulligans = 0
        self.turn_start = 0

    def __repr__(self):
        return f"<Player {self.name}>"


@dataclass
class StackItem:
    id: int
    kind: str                      # spell | ability
    src: Obj
    ctrl: Player
    ab: Any = None                 # Ability for abilities; spell Ability (or None) for spells
    effects: list = field(default_factory=list)
    specs: list = field(default_factory=list)
    targets: list = field(default_factory=list)    # per spec: list of Obj/Player
    x: int = 0
    evt: Optional[dict] = None
    text: str = ""
    countered: bool = False
    aura_target: Any = None
    parts: list = field(default_factory=list)   # [(effects, specs, targets)] for spells


@dataclass
class Action:
    kind: str                      # pass | land | cast | activate | mana
    obj: Optional[Obj] = None
    idx: int = 0                   # ability index
    label: str = ""
    zone: str = ""
    partial: bool = False          # card text the engine only partly implements
    dead: bool = False             # nothing of the spell can be executed

    def key(self):
        return (self.kind, self.obj.id if self.obj else None, self.idx)


@dataclass
class Choice:
    """A decision put to a player (targets, modes, discards, search results...)."""
    kind: str                      # targets | mode | yesno | discard | search | order | scry | x | sacrifice | other
    prompt: str
    options: list
    labels: list
    min: int = 1
    max: int = 1
    source: Any = None
    default: list = field(default_factory=list)
    info: dict = field(default_factory=dict)


@dataclass
class Event:
    type: str
    data: dict
    turn: int = 0
    step: str = ""
