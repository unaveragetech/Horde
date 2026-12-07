"""`Eye`: what a seated player can legitimately know.

AI opponents and the tutor read the game *only* through this class, which exposes
public information plus the observer's own hand/library - never an opponent's hand
or library contents.  (tests/test_engine.py checks the AI modules respect that.)
"""
from __future__ import annotations

from .state import Obj, Player

EVASION = ("flying", "menace", "unblockable", "shadow", "trample")


class Eye:
    def __init__(self, game, me: Player):
        self._g = game
        self.me = me

    # --- table
    @property
    def turn(self): return self._g.turn
    @property
    def step(self): return self._g.step
    @property
    def active(self): return self._g.active
    @property
    def my_turn(self): return self._g.active is self.me
    @property
    def alive(self): return self._g.alive
    @property
    def opponents(self): return self._g.opponents(self.me)
    @property
    def stack(self): return list(self._g.stack)
    @property
    def attackers(self): return dict(self._g.attackers)

    def round_no(self): return (self._g.turn - 1) // max(1, len(self._g.players)) + 1

    # --- public info about any player
    def life(self, p): return p.life
    def hand_size(self, p): return len(p.hand)
    def library_size(self, p): return len(p.library)
    def graveyard(self, p): return list(p.graveyard)
    def command_zone(self, p): return list(p.command)
    def board(self, p): return [o for o in self._g.battlefield if o.controller is p]
    def creatures(self, p): return [o for o in self.board(p) if self._g.is_creature(o)]
    def lands(self, p): return [o for o in self.board(p) if "land" in o.d.types]
    def cmd_damage(self, victim, cmdr): return victim.cmd_damage[cmdr.id]
    def identity(self, p): return set(p.identity)
    def archetype_hint(self, p): return p.archetype

    # --- own information
    def my_hand(self): return list(self.me.hand)
    def my_library_cards(self): return list(self.me.library)      # only used when I'm searching

    # --- computed public facts
    def power(self, o): return self._g.power(o) or 0
    def toughness(self, o): return self._g.toughness(o) or 0
    def kws(self, o): return self._g.kws_of(o)
    def has(self, o, kw): return self._g.has_kw(o, kw)
    def types(self, o): return self._g.types_of(o)
    def colors(self, o): return self._g.colors_of(o)
    def is_creature(self, o): return self._g.is_creature(o)
    def can_attack(self, o): return self._g.can_attack_with(o) if o.controller is self._g.active else self.would_untap_attack(o)
    def can_block_legal(self, blocker, attacker):
        """Rules check for blocking ignoring the current attack declaration."""
        g = self._g
        if not g.is_creature(blocker) or blocker.tapped:
            return False
        if g.has_kw(attacker, "flying") and not (g.has_kw(blocker, "flying") or g.has_kw(blocker, "reach")):
            return False
        if g.has_kw(attacker, "unblockable") or g.has_kw(attacker, "shadow"):
            return False
        if g.protected_from(attacker, blocker):
            return False
        return True

    def would_untap_attack(self, o):
        g = self._g
        return g.is_creature(o) and not g.has_kw(o, "defender")

    def open_mana(self, p):
        """Public inference: untapped lands + mana rocks/creatures the table can see."""
        n = 0
        for o in self.board(p):
            if o.tapped:
                continue
            if self._g.mana_abilities(o) and not (self._g.is_creature(o) and self._g.summoning_sick(o)):
                n += 1
        return n

    def mana_available(self):
        return sum(len(s.options[0]) if s.options else 0 for s in self._g.mana_sources(self.me)) + sum(self.me.pool.values())

    def my_lands_total(self): return len(self.lands(self.me))
    def mana_producers(self, p):
        return [o for o in self.board(p) if self._g.mana_abilities(o)]

    # --- evaluation helpers
    def value(self, o) -> float:
        g = self._g
        d = o.d
        v = d.cmc * 0.4
        if g.is_creature(o):
            p, t = self.power(o), self.toughness(o)
            v += p * 1.5 + t * 0.7
            k = self.kws(o)
            bonus = {"flying": 2.0 if p else 0.5, "deathtouch": 2.0, "lifelink": 1.5, "trample": 1.0,
                     "first strike": 1.0, "double strike": 3.0, "haste": 0.5, "hexproof": 1.0,
                     "indestructible": 3.0, "menace": 1.0, "vigilance": 0.5, "reach": 0.3}
            v += sum(b for kw, b in bonus.items() if kw in k)
        elif "planeswalker" in d.types:
            v += 6 + o.counters["loyalty"] * 0.5
        elif "artifact" in d.types or "enchantment" in d.types:
            v += 1.5
        elif "land" in d.types:
            v = 1.0
        v += 1.2 * sum(1 for a in d.abilities if a.kind in ("triggered", "activated", "static") and a.complete
                       and not (a.kind == "static" and a.static and a.static.kind in ("etb_tapped", "etb_tapped_unless", "shock")))
        if o.is_commander:
            v += 2
        return v

    def board_value(self, p) -> float:
        return sum(self.value(o) for o in self.board(p) if "land" not in o.d.types)

    def threat_to(self, p, victim=None) -> float:
        """How dangerous is p's board (to victim, or to the table)?"""
        creatures = self.creatures(p)
        dmg = sum(self.power(o) for o in creatures if not self.has(o, "defender"))
        return dmg * 1.0 + 0.35 * self.board_value(p) + 0.1 * len(p.hand)

    def potential_damage_next_turn(self, attacker_p):
        return sum(self.power(o) for o in self.creatures(attacker_p) if not self.has(o, "defender"))

    def commander_dangers(self, p):
        """Opposing commanders with >= 14 damage already dealt to p."""
        out = []
        for q in self.alive:
            for c in list(q.command) + [o for o in self.board(q) if o.is_commander]:
                if q is not p and c.owner is q and p.cmd_damage[c.id] >= 14:
                    out.append(c)
        return out
