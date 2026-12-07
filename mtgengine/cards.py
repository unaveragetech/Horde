"""Static card definitions, mana costs and the mana-payment solver."""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

from .scryfall import DB_PATH

COLORS = "WUBRG"
CARD_TYPES = {"artifact", "creature", "enchantment", "instant", "land", "planeswalker",
              "sorcery", "battle", "kindred", "tribal"}
SYM = re.compile(r"\{([^}]+)\}")


@dataclass
class ManaCost:
    generic: int = 0
    pips: Counter = field(default_factory=Counter)      # W U B R G C
    hybrid: list = field(default_factory=list)          # [("W","U")] or [("2","W")]
    phyrexian: list = field(default_factory=list)       # ["G"]
    x: int = 0

    @classmethod
    def parse(cls, s: str) -> "ManaCost":
        c = cls()
        for sym in SYM.findall(s or ""):
            if sym.isdigit():
                c.generic += int(sym)
            elif sym == "X":
                c.x += 1
            elif sym in "WUBRGC":
                c.pips[sym] += 1
            elif sym.endswith("/P"):
                c.phyrexian.append(sym[0])
            elif "/" in sym:
                c.hybrid.append(tuple(sym.split("/")[:2]))
            else:                       # {S}, {E}, ... : no source can pay it
                c.pips[sym] += 1
        return c

    @property
    def cmc(self) -> int:
        return (self.generic + sum(self.pips.values()) + len(self.hybrid)
                + len(self.phyrexian))

    def plus(self, o: "ManaCost") -> "ManaCost":
        c = ManaCost(self.generic + o.generic, Counter(self.pips), list(self.hybrid) + list(o.hybrid),
                     list(self.phyrexian) + list(o.phyrexian), self.x + o.x)
        c.pips.update(o.pips)
        return c

    def plus_generic(self, n: int) -> "ManaCost":
        c = ManaCost(self.generic + n, Counter(self.pips), list(self.hybrid),
                     list(self.phyrexian), self.x)
        c.generic = max(0, c.generic)
        return c

    def is_free(self) -> bool:
        return not (self.generic or self.pips or self.hybrid or self.phyrexian or self.x)

    def __str__(self):
        out = ""
        if self.x:
            out += "{X}" * self.x
        if self.generic:
            out += f"{{{self.generic}}}"
        for k in "WUBRGC":
            out += f"{{{k}}}" * self.pips.get(k, 0)
        out += "".join(f"{{{a}/{b}}}" for a, b in self.hybrid)
        out += "".join(f"{{{c}/P}}" for c in self.phyrexian)
        return out or "{0}"


@dataclass(eq=False)
class CardDef:
    name: str
    mana_cost: str = ""
    cmc: float = 0
    type_line: str = ""
    text: str = ""
    power: Optional[int] = None
    toughness: Optional[int] = None
    loyalty: Optional[int] = None
    colors: str = ""
    color_identity: str = ""
    keywords: frozenset = frozenset()
    layout: str = "normal"
    commander_legal: str = "legal"
    can_be_commander: bool = False
    types: frozenset = frozenset()
    supertypes: frozenset = frozenset()
    subtypes: frozenset = frozenset()
    cost: ManaCost = field(default_factory=ManaCost)
    _abilities: Optional[list] = None
    token: bool = False

    @property
    def abilities(self):
        if self._abilities is None:
            from .abilities import parse_card
            self._abilities = parse_card(self)
        return self._abilities

    @property
    def is_creature(self): return "creature" in self.types
    @property
    def is_land(self): return "land" in self.types
    @property
    def is_permanent(self): return bool(self.types & {"artifact", "creature", "enchantment", "land", "planeswalker", "battle"})
    @property
    def is_instant_speed(self): return "instant" in self.types or "flash" in self.keywords

    def __repr__(self): return f"<{self.name}>"


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0 if v in ("*", "X") or (v and "*" in str(v)) else None


def make_def(name, mana_cost, cmc, type_line, text, power, toughness, loyalty, colors,
             color_identity, keywords, layout="normal", legal="legal", can_cmd=False, token=False):
    front = (type_line or "").split("//")[0].strip()
    left, _, right = front.partition("—")
    if not right and "-" in front and "�" in front:
        left, _, right = front.partition("�")
    words = left.lower().split()
    supertypes = frozenset(w for w in words if w in ("legendary", "basic", "snow", "world"))
    types = frozenset(w for w in words if w in CARD_TYPES)
    subtypes = frozenset(w.lower() for w in right.split())
    kws = frozenset(k.strip().lower() for k in (keywords or "").split(",") if k.strip())
    return CardDef(name, mana_cost or "", cmc or 0, type_line or "", text or "", _num(power),
                   _num(toughness), _num(loyalty), colors or "", color_identity or "", kws,
                   layout, legal, bool(can_cmd), types, supertypes, subtypes,
                   ManaCost.parse((mana_cost or "").split("//")[0]), None, token)


class CardDB:
    """Read-only access to the oracle table (built by mtgengine.scryfall)."""

    def __init__(self, path=DB_PATH):
        if not path.exists():
            from .scryfall import sync
            sync()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._cache: dict[str, CardDef] = {}

    def get(self, name: str) -> Optional[CardDef]:
        key = name.strip().lower()
        if key in self._cache:
            return self._cache[key]
        r = self.db.execute("SELECT * FROM oracle WHERE name=? COLLATE NOCASE", (name.strip(),)).fetchone()
        if not r:   # "Front // Back" -> try front face name, then LIKE prefix for DFC
            r = self.db.execute("SELECT * FROM oracle WHERE name LIKE ? COLLATE NOCASE",
                                (name.strip() + " //%",)).fetchone()
        if not r:
            return None
        d = make_def(r["name"], r["mana_cost"], r["cmc"], r["type_line"], r["oracle_text"],
                     r["power"], r["toughness"], r["loyalty"], r["colors"], r["color_identity"],
                     r["keywords"], r["layout"], r["commander_legal"], r["can_be_commander"])
        self._cache[key] = d
        return d

    def search(self, like: str, limit=20):
        return [r["name"] for r in self.db.execute(
            "SELECT name FROM oracle WHERE name LIKE ? COLLATE NOCASE LIMIT ?", (f"%{like}%", limit))]


_default_db: Optional[CardDB] = None


def card_db() -> CardDB:
    global _default_db
    if _default_db is None:
        _default_db = CardDB()
    return _default_db


def token_def(name, power, toughness, colors="", types=("creature",), subtypes=(), keywords=(), text=""):
    ty = " ".join(t.capitalize() for t in types)
    tl = f"Token {ty} — {' '.join(subtypes)}".strip() if subtypes else f"Token {ty}"
    d = make_def(name, "", 0, tl, text, power, toughness, None, colors, "", ",".join(keywords), token=True)
    d.types = frozenset(types)
    d.subtypes = frozenset(s.lower() for s in subtypes)
    return d


# ---------------------------------------------------------------- mana payment

@dataclass
class ManaSource:
    obj: object                 # permanent that will be tapped / sacrificed
    options: list               # e.g. ["G"], ["W","U"], ["CC"]
    ability_idx: int = -1
    life: int = 0               # life paid when used (painlands)
    sac: bool = False           # treasure

    def flex(self):
        return len(self.options)


def _can_make(src: ManaSource, color: str) -> bool:
    return any(color in o for o in src.options)


def plan_payment(cost: ManaCost, x: int, sources: list, pool: Counter, life_ok: int = 0):
    """Return (assignments, pool_spent, life) or None.

    assignments = [(ManaSource, option_string)] to tap.  Pool mana is used first.
    Search is bounded; sources are tried least-flexible-first so the first
    success keeps flexible lands untapped when possible.
    """
    base_generic = cost.generic + cost.x * x
    total_cap = sum(pool.values()) + sum(max(len(o) for o in s.options) for s in sources)
    if total_cap + 0 < cost.cmc + cost.x * x - len(cost.phyrexian) - (life_ok // 2 and 0):
        if total_cap < base_generic + sum(cost.pips.values()) + len(cost.hybrid):
            return None
    srcs = sorted(sources, key=lambda s: (s.flex(), s.life, -max(len(o) for o in s.options)))
    nodes = [0]

    # expand hybrid / phyrexian into branch alternatives
    branch_lists = []
    for a, b in cost.hybrid:
        branch_lists.append([("c", a), ("c", b)] if a != "2" else [("c", b), ("g", 2)])
    for c in cost.phyrexian:
        branch_lists.append([("c", c), ("life", 2)])

    def solve_with(colored: list, generic: int, life: int):
        pool_left = Counter(pool)
        spent = Counter()
        need = []
        for col in colored:
            if col != "C" and pool_left[col] > 0:
                pool_left[col] -= 1; spent[col] += 1
            elif col == "C" and pool_left["C"] > 0:
                pool_left["C"] -= 1; spent["C"] += 1
            else:
                need.append(col)
        # generic from pool (any color, prefer colors not otherwise needed)
        g = generic
        for k in list(pool_left):
            take = min(pool_left[k], g)
            pool_left[k] -= take; spent[k] += take; g -= take
        used: list = []

        def dfs(i, avail, taken, floating):
            nodes[0] += 1
            if nodes[0] > 30000:
                return None
            if i == len(need):
                # generic from remaining sources
                got = floating
                chosen = list(taken)
                rest = [s for s in avail]
                gneed = g - got
                for s in sorted(rest, key=lambda s: (s.flex(), s.life)):
                    if gneed <= 0:
                        break
                    opt = max(s.options, key=len)
                    chosen.append((s, opt)); gneed -= len(opt)
                return chosen if gneed <= 0 else None
            col = need[i]
            for s in avail:
                for o in s.options:
                    if col in o:
                        rest_avail = [t for t in avail if t is not s]
                        fl = floating + len(o) - 1
                        r = dfs(i + 1, rest_avail, taken + [(s, o)], fl)
                        if r is not None:
                            return r
            return None

        res = dfs(0, srcs, [], 0)
        if res is None:
            return None
        return res, spent

    def expand(i, colored, generic, life):
        if i == len(branch_lists):
            if life > life_ok:
                return None
            r = solve_with(colored, generic, life)
            if r:
                return r[0], r[1], life + sum(s.life for s, _ in r[0])
            return None
        for kind, val in branch_lists[i]:
            if kind == "c":
                r = expand(i + 1, colored + [val], generic, life)
            elif kind == "g":
                r = expand(i + 1, colored, generic + val, life)
            else:
                r = expand(i + 1, colored, generic, life + val)
            if r:
                return r
        return None

    colored0 = [c for c, n in cost.pips.items() for _ in range(n)]
    return expand(0, colored0, base_generic, 0)
