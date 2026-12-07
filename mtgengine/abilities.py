"""Oracle-text interpreter: turns rules text into executable abilities.

This is a template parser, not a full natural-language engine.  Every ability
it cannot fully understand is flagged ``complete=False`` so the engine (and the
tutor) can say so honestly instead of silently doing the wrong thing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .cards import ManaCost, CARD_TYPES

NUMW = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "x": "X"}
COLOR_WORDS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
EVASION_KW = ["flying", "first strike", "double strike", "deathtouch", "lifelink", "trample",
              "vigilance", "haste", "reach", "menace", "hexproof", "indestructible", "defender",
              "flash", "shroud", "unblockable"]
LANDWALKS = {"plainswalk": "plains", "islandwalk": "island", "swampwalk": "swamp",
             "mountainwalk": "mountain", "forestwalk": "forest"}
# engine-level pseudo keywords produced by static text ("~ can't block" -> cant_block ...)
ENGINE_KW = {"exalted", "cant_block", "cant_attack", "must_attack", "uncounterable", "changeling"} | set(LANDWALKS)
SIMPLE_KW = set(EVASION_KW) | {"infect", "prowess", "fear", "intimidate", "shadow", "skulk",
                               "undying", "persist", "wither", "horsemanship"} | ENGINE_KW
ALL_KW = (r"(flying|first strike|double strike|deathtouch|lifelink|trample|vigilance|haste|reach|"
          r"menace|hexproof|indestructible|defender|shroud)")


FAIL_LOG = None          # set to a list by tools/coverage.py to record every clause the parser can't handle
_CUR = [""]


def _note(kind, text):
    if FAIL_LOG is not None:
        FAIL_LOG.append((_CUR[0], kind, text))


def to_num(w):
    w = (w or "").strip().lower()
    if w.isdigit():
        return int(w)
    return NUMW.get(w)


# ------------------------------------------------------------------ data model

@dataclass
class Filter:
    types: set = field(default_factory=set)       # any-of
    nontypes: set = field(default_factory=set)
    subtypes: set = field(default_factory=set)
    nonsubtypes: set = field(default_factory=set)
    controller: str = "any"                        # any | you | opp
    other: bool = False
    keywords: set = field(default_factory=set)
    nokeywords: set = field(default_factory=set)
    colors: set = field(default_factory=set)
    noncolors: set = field(default_factory=set)
    tapped: Optional[bool] = None
    attacking: bool = False
    token: Optional[bool] = None
    legendary: bool = False
    power_max: Optional[int] = None
    power_min: Optional[int] = None
    cmc_max: Optional[int] = None
    cmc_min: Optional[int] = None
    basic: bool = False
    nonbasic: bool = False
    combatant: bool = False       # attacking or blocking
    anyof: list = field(default_factory=list)     # "a Zombie or an Elf": matches if ANY sub-filter matches

    def matches(self, g, o, ctrl, source=None) -> bool:
        if o is None:
            return False
        if self.anyof and not any(f.matches(g, o, ctrl, source) for f in self.anyof):
            return False
        d = o.d
        types = g.types_of(o)
        if self.types and not (types & self.types) and "permanent" not in self.types:
            return False
        if self.nontypes & types:
            return False
        if self.subtypes and not (g.subtypes_of(o) & self.subtypes):
            return False
        if self.nonsubtypes & g.subtypes_of(o):
            return False
        if self.controller == "you" and o.controller is not ctrl:
            return False
        if self.controller == "opp" and (o.controller is ctrl):
            return False
        if self.other and source is not None and o is source:
            return False
        for k in self.keywords:
            if not g.has_kw(o, k):
                return False
        for k in self.nokeywords:
            if g.has_kw(o, k):
                return False
        col = g.colors_of(o)
        if self.colors and not (self.colors & col):
            return False
        if self.noncolors & col:
            return False
        if self.tapped is not None and o.tapped != self.tapped:
            return False
        if self.attacking and o.id not in g.attackers:
            return False
        if self.combatant and o.id not in g.attackers and not any(o in v for v in g.blockers.values()):
            return False
        if self.token is not None and o.is_token != self.token:
            return False
        if self.legendary and "legendary" not in d.supertypes:
            return False
        if self.basic and "basic" not in d.supertypes:
            return False
        if self.nonbasic and "basic" in d.supertypes:
            return False
        if self.power_max is not None and (g.power(o) is None or g.power(o) > self.power_max):
            return False
        if self.power_min is not None and (g.power(o) is None or g.power(o) < self.power_min):
            return False
        if self.cmc_max is not None and d.cmc > self.cmc_max:
            return False
        if self.cmc_min is not None and d.cmc < self.cmc_min:
            return False
        return True


@dataclass
class TargetSpec:
    kind: str = "obj"            # obj | player | any | spell | gycard
    filt: Filter = field(default_factory=Filter)
    players: str = "any"         # for kind player/gycard: any | opp | you
    count: int = 1
    up_to: bool = False
    zone: str = "battlefield"    # battlefield | graveyard | stack
    desc: str = ""


@dataclass
class Effect:
    op: str
    a: dict = field(default_factory=dict)
    optional: bool = False
    if_you_do: bool = False
    cond: str = ""               # "kicked": only runs if the spell was kicked
    cnd: Optional[tuple] = None  # parsed condition checked at resolution (see Game.cond_ok)


@dataclass
class ActCost:
    mana: ManaCost = field(default_factory=ManaCost)
    tap: bool = False
    sac_self: bool = False
    sac_filter: Optional[Filter] = None
    life: int = 0
    discard: int = 0
    loyalty: Optional[int] = None
    loyalty_x: bool = False
    exile_self: bool = False


@dataclass
class Trigger:
    event: str
    who: str = "self"            # self | you | opp | any
    filt: Optional[Filter] = None
    step_owner: str = "you"      # for phase triggers: you | each | opp
    nth: int = 0                 # "your second spell each turn"


@dataclass
class Static:
    kind: str                    # buff | etb_tapped | etb_tapped_unless | cost_reduce | shock | ward
    filt: Optional[Filter] = None
    dp: int = 0
    dt: int = 0
    kws: tuple = ()
    scope: str = "filter"        # filter | enchanted | equipped
    n: int = 0
    cond: str = ""
    cnd: Optional[tuple] = None  # parsed condition: ("turn_you",) | ("control", Filter) | ("life_ge", n) | ("attacking",)...


@dataclass
class Ability:
    kind: str                    # spell | activated | triggered | static | mana | keyword
    text: str = ""
    cost: Optional[ActCost] = None
    effects: list = field(default_factory=list)
    targets: list = field(default_factory=list)
    trigger: Optional[Trigger] = None
    static: Optional[Static] = None
    modes: list = field(default_factory=list)     # list[(effects, targets)]
    mana: list = field(default_factory=list)      # options for mana abilities
    sorcery: bool = False
    zone: str = "battlefield"
    complete: bool = True
    optional: bool = False
    keyword: str = ""
    equip: bool = False
    aura: Optional[Filter] = None
    pick: int = 1
    icnd: Optional[tuple] = None  # intervening "if": checked when it triggers and again on resolution
    once_turn: bool = False      # "activate only once each turn"
    own_turn: bool = False       # "activate only during your turn"


# -------------------------------------------------------------- filter parsing

_subtypes_cache: Optional[set] = None


def known_subtypes() -> set:
    global _subtypes_cache
    if _subtypes_cache is None:
        from .cards import card_db
        s = set()
        for (tl,) in card_db().db.execute("SELECT type_line FROM oracle WHERE type_line LIKE '%—%'"):
            for part in tl.split("//"):
                _, _, r = part.partition("—")
                s.update(w.lower() for w in r.split())
        _subtypes_cache = s
    return _subtypes_cache


def _singular(w: str) -> str:
    if w == "elves":
        return "elf"
    if w.endswith("ves"):
        return w[:-3] + "f"
    if w.endswith("ies"):
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


_OPP_RE = (r"(an opponent controls|opponents control|your opponents control|an opponent's control|"
           r"you don't control)")


def parse_filter(p: str) -> Optional[Filter]:
    p = p.strip().lower().rstrip(".,")
    f = Filter()
    if re.search(r"\b(you control|under your control)\b", p):
        f.controller = "you"
    elif re.search(_OPP_RE, p):
        f.controller = "opp"
    p = re.sub(r"\b(you control|under your control)\b", "", p)
    p = re.sub(_OPP_RE, "", p)
    p = re.sub(r"\s+", " ", p).strip()
    if re.match(r"^(other|another) ", p):
        f.other = True
        p = re.sub(r"^(other|another) ", "", p)
    m = re.search(r"\bwith (power|mana value) (\d+) or (less|greater)\b", p)
    if m:
        key = ("power" if m.group(1) == "power" else "cmc") + ("_max" if m.group(3) == "less" else "_min")
        setattr(f, key, int(m.group(2)))
        p = p.replace(m.group(0), "")
    for m in re.finditer(r"\bwith " + ALL_KW + r"\b", p):
        f.keywords.add(m.group(1))
    p = re.sub(r"\bwith " + ALL_KW + r"\b", "", p)
    for m in re.finditer(r"\bwithout " + ALL_KW + r"\b", p):
        f.nokeywords.add(m.group(1))
    p = re.sub(r"\bwithout " + ALL_KW + r"\b", "", p)
    if "attacking or blocking" in p:
        f.combatant = True
        p = p.replace("attacking or blocking", "")
    words = [w for w in re.split(r"[\s,]+", p) if w and w not in ("or", "and", "a", "an", "the", "target")]
    sub = known_subtypes()
    for w in words:
        if w.startswith("non") and len(w) > 3:
            rest = w[3:].lstrip("-")
            if rest in COLOR_WORDS:
                f.noncolors.add(COLOR_WORDS[rest])
            elif rest == "basic":
                f.nonbasic = True
            elif rest == "token":
                f.token = False
            elif rest in CARD_TYPES:
                f.nontypes.add(rest)
            elif _singular(rest) in sub:
                f.nonsubtypes.add(_singular(rest))
            else:
                return None
            continue
        ws = "creature" if w in ("creature", "creatures") else _singular(w)
        if w in COLOR_WORDS:
            f.colors.add(COLOR_WORDS[w])
        elif w == "tapped":
            f.tapped = True
        elif w == "untapped":
            f.tapped = False
        elif w == "attacking":
            f.attacking = True
        elif w == "blocking":
            f.attacking = False
            f.combatant = True
        elif w in ("token", "tokens"):
            f.token = True
        elif w == "legendary":
            f.legendary = True
        elif w == "basic":
            f.basic = True
        elif w in ("permanent", "permanents"):
            f.types.add("permanent")
        elif ws in CARD_TYPES:
            f.types.add(ws)
        elif ws in sub:
            f.subtypes.add(ws)
        else:
            return None
    if not f.types:
        f.types.add("permanent")
    return f


def parse_target(phrase: str) -> Optional[TargetSpec]:
    p = phrase.strip().lower().rstrip(".")
    ts = TargetSpec(desc=phrase.strip())
    m = re.match(r"^up to (\w+) (.*)", p)
    if m and to_num(m.group(1)):
        ts.up_to = True
        ts.count = to_num(m.group(1))
        p = m.group(2)
    m = re.match(r"^(two|three|\d+) target (.*)", p)
    if m:
        ts.count = to_num(m.group(1))
        p = "target " + m.group(2)
    p = p.replace("another target", "target other")
    if p in ("any target", "target any target"):
        ts.kind = "any"
        return ts
    if re.match(r"^target (player|opponent)$", p):
        ts.kind = "player"
        ts.players = "opp" if "opponent" in p else "any"
        return ts
    if re.match(r"^target (creature or player|player or planeswalker|opponent or planeswalker|creature or planeswalker)$", p):
        if "creature or planeswalker" in p:
            ts.filt = Filter(types={"creature", "planeswalker"})
            return ts
        ts.kind = "any"
        return ts
    m = re.match(r"^target (.*?)\s*spell(?: with mana value (\d+) or (greater|less))?$", p)
    if m:
        ts.kind = "spell"
        ts.zone = "stack"
        if m.group(2):
            if m.group(3) == "greater":
                ts.filt.cmc_min = int(m.group(2))
            else:
                ts.filt.cmc_max = int(m.group(2))
        for w in re.split(r"\s+or\s+|\s+", m.group(1).strip()):
            if w in CARD_TYPES:
                ts.filt.types.add(w)
            elif w.startswith("non") and w[3:] in CARD_TYPES:
                ts.filt.nontypes.add(w[3:])
        return ts
    m = re.match(r"^target (.*?) cards? in (your|a|an opponent's|target player's) graveyard$", p)
    if m:
        ts.kind = "gycard"
        ts.zone = "graveyard"
        f = parse_filter(m.group(1))
        if f is None:
            return None
        ts.filt = f
        ts.players = "you" if m.group(2) == "your" else "any"
        return ts
    m = re.match(r"^target (.*)", p)
    if m:
        f = parse_filter(m.group(1))
        if f is None:
            return None
        ts.filt = f
        return ts
    return None


def parse_group(phrase: str) -> Optional[Filter]:
    p = phrase.strip().lower().rstrip(".")
    p = re.sub(r"^(each|all) ", "", p)
    p = p.replace(" and each ", " or ").replace(" and all ", " or ")
    return parse_filter(p)


# ---------------------------------------------------------- sentence parsing

class Ctx:
    def __init__(self, name):
        self.name = name
        self.targets: list = []

    def add_target(self, ts: TargetSpec) -> int:
        self.targets.append(ts)
        return len(self.targets) - 1


def _amt(s):
    return to_num(s)


def parse_color_words(s):
    return "".join(COLOR_WORDS[w] for w in re.findall(r"white|blue|black|red|green", s))


def parse_token(s: str, n):
    s = s.strip().lower().rstrip(".")
    named = {"treasure": ("Treasure", ("artifact",), ("treasure",)),
             "food": ("Food", ("artifact",), ("food",)),
             "clue": ("Clue", ("artifact",), ("clue",)),
             "blood": ("Blood", ("artifact",), ("blood",))}
    for k, (nm, tys, subs) in named.items():
        if re.match(rf"^({k}) tokens?", s):
            return Effect("token", {"n": n, "name": nm, "p": None, "t": None, "colors": "",
                                    "types": tys, "subtypes": subs, "kws": ()})
    m = re.match(r"^(\d+)/(\d+) ((?:(?:white|blue|black|red|green|colorless)(?:,? and | )?)*)"
                 r"((?:artifact |legendary |enchantment )*)([a-z' -]*?) ?(creature )?tokens?"
                 r"(?: with (.*))?$", s)
    if not m:
        return None
    cols = parse_color_words(m.group(3) or "")
    types = ["creature"] + [w for w in (m.group(4) or "").split() if w in CARD_TYPES]
    sub = tuple(w for w in re.split(r"\s+", (m.group(5) or "").strip()) if w and w != "and")
    kws = tuple(re.findall(ALL_KW, m.group(7) or ""))
    nm = " ".join(w.capitalize() for w in sub) or "Token"
    return Effect("token", {"n": n, "name": nm, "p": int(m.group(1)), "t": int(m.group(2)),
                            "colors": cols, "types": tuple(types), "subtypes": sub, "kws": kws})


def _per(s: str):
    m = re.search(r"\s*for each (.+)$", s)
    if m:
        f = parse_group(m.group(1))
        if f is not None:
            return s[:m.start()], f
    return s, None


_WHO = {"you": "you", "each player": "each", "each opponent": "each_opp", None: "you"}


def _who_or_target(who_phrase, cx, a):
    who = _WHO.get(who_phrase)
    if who:
        a["who"] = who
        return True
    ts = parse_target(who_phrase)
    if ts is None:
        return False
    a["tgt"] = cx.add_target(ts)
    return True


def parse_sentence(s: str, cx: Ctx) -> Optional[list]:
    s = s.strip().rstrip(".").strip()
    if not s:
        return []
    low = s.lower().replace(cx.name.lower(), "~")
    opt = False
    if low.startswith("you may "):
        opt = True
        low = low[8:]
    mk = re.match(r"^if (?:~|this spell|it) was kicked, (.+)$", low)
    if mk and " instead" not in low:
        r = parse_sentence(mk.group(1), cx)
        if r is None:
            return None
        for e in r:
            e.cond = "kicked"
        return r
    if low.startswith("if you do, "):
        r = parse_sentence(low[11:], cx)
        if r is None:
            return None
        for e in r:
            e.if_you_do = True
        return r
    whole = _parse_one(low, cx)
    if whole is not None:
        if opt and whole:
            whole[0].optional = True
        return whole
    parts = re.split(r", then | and (?=(?:you |each |draw |create |put |target |~ |return |gain |scry |sacrifice ))", low)
    if len(parts) > 1 and all(len(x) > 3 for x in parts):
        out = []
        for part in parts:
            r = parse_sentence(part, cx)
            if r is None:
                return None
            out += r
        if out and opt:
            out[0].optional = True
        return out
    r = _parse_one(low, cx)
    if r is None:
        return None
    if opt and r:
        r[0].optional = True
    return r


def _tgt_or_group(phrase, cx):
    ph = phrase.strip().lower().rstrip(".")
    if ph in ("~", "it", "this permanent"):
        return {"self": True}
    if ph == "you":
        return {"who": "you"}
    if ph in ("each opponent", "each other player", "your opponents", "all opponents"):
        return {"who": "each_opp"}
    if ph in ("each player", "all players"):
        return {"who": "each"}
    if ph.startswith(("each ", "all ")) or re.match(r"^(other )?[a-z ]+s you control$", ph):
        f = parse_group(ph)
        return {"group": f} if f else None
    ts = parse_target(ph)
    if ts is None:
        return None
    return {"tgt": cx.add_target(ts)}


def _parse_one(low: str, cx: Ctx) -> Optional[list]:
    low = re.sub(r"^it deals ", "~ deals ", low)
    if re.fullmatch(r"(it|they) can't be regenerated", low):
        return []
    if low in ("investigate",):
        return [Effect("token", {"n": 1, "name": "Clue", "p": None, "t": None, "colors": "",
                                 "types": ("artifact",), "subtypes": ("clue",), "kws": ()})]
    m = re.match(r"^its controller gains life equal to its power$", low)
    if m:
        return [Effect("gain_life_power", {"tgt": 0})]
    m = re.match(r"^its controller may search their library for a basic land card, put that card onto the battlefield tapped, then shuffle$", low)
    if m:
        return [Effect("search", {"n": 1, "upto": True, "filt": Filter(types={"land"}, basic=True),
                                  "dest": "battlefield", "tapped": True, "who": "tgt_controller", "tgt": 0})]
    m = re.match(r"^search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and the other into your hand,? then shuffle$", low)
    if m:
        return [Effect("search", {"n": 1, "upto": True, "filt": Filter(types={"land"}, basic=True),
                                  "dest": "battlefield", "tapped": True}),
                Effect("search", {"n": 1, "upto": True, "filt": Filter(types={"land"}, basic=True),
                                  "dest": "hand", "tapped": False})]
    m = re.match(r"^create a number of (.+?) tokens? equal to ~'s power$", low)
    if m:
        e = parse_token("1/1 " + re.sub(r"^1/1 ", "", m.group(1)) + " token", "power") if re.match(r"^\d+/\d+", m.group(1)) \
            else parse_token(m.group(1) + " token", "power")
        return [e] if e else None
    m = re.match(r"^its controller (investigates|creates (?:a|an) (.+?) tokens?)$", low)
    if m:
        if m.group(1) == "investigates":
            e = Effect("token", {"n": 1, "name": "Clue", "p": None, "t": None, "colors": "",
                                 "types": ("artifact",), "subtypes": ("clue",), "kws": ()})
        else:
            e = parse_token(m.group(2) + " token", 1)
        if e is None:
            return None
        e.a["ctrl_tgt"] = 0
        return [e]
    if low == "~ can't be countered":
        return []
    if low in ("regenerate ~", "regenerate it"):
        return [Effect("regenerate", {"self": True})]
    m = re.match(r"^regenerate (target .+)$", low)
    if m:
        ts = parse_target(m.group(1))
        return [Effect("regenerate", {"tgt": cx.add_target(ts)})] if ts else None
    if low == "untap ~":
        return [Effect("untap", {"self": True})]
    if low == "proliferate":
        return [Effect("proliferate", {})]
    if low in ("you become the monarch", "you become the monarch."):
        return [Effect("monarch", {})]
    m = re.match(r"^(tap|untap) (all|each) (.+)$", low)
    if m:
        f = parse_group(m.group(3))
        return [Effect(m.group(1), {"group": f})] if f else None
    m = re.match(r"^gain control of (target .+?)$", low)
    if m and " until " not in low:
        ts = parse_target(m.group(1))
        return [Effect("gaincontrol", {"tgt": cx.add_target(ts)})] if ts else None
    m = re.match(r"^exile (target .+?) until ~ leaves the battlefield$", low)
    if m:
        ts = parse_target(m.group(1))
        return [Effect("exile", {"tgt": cx.add_target(ts), "until_leaves": True})] if ts else None
    m = re.match(r"^(target .+?|each creature|creatures you control|~) can't (block|be blocked)(?: this turn)?$", low)
    if m and "this turn" in low:
        t = _tgt_or_group(m.group(1), cx)
        if t is None:
            return None
        return [Effect("pump", {"dp": 0, "dt": 0, "kws": ("cant_block" if m.group(2) == "block" else "unblockable",), **t})]
    # ---- damage
    m = re.match(r"^~ deals (x|\d+) damage to (.+)$", low)
    if m:
        rest, per = _per(m.group(2))
        t = _tgt_or_group(rest, cx)
        if t is None:
            return None
        return [Effect("damage", {"amount": _amt(m.group(1)), "per": per, **t})]
    m = re.match(r"^~ deals damage equal to its power to (.+)$", low)
    if m:
        t = _tgt_or_group(m.group(1), cx)
        return [Effect("damage", {"amount": "power", **t})] if t else None
    m = re.match(r"^(target creature you control) fights (target creature (?:you don't control|an opponent controls))$", low)
    if m:
        a = cx.add_target(parse_target(m.group(1)))
        b = cx.add_target(parse_target("target creature an opponent controls"))
        return [Effect("fight", {"a": a, "b": b})]
    m = re.match(r"^(target creature you control) deals damage equal to its power to (target .+ (?:you don't control|an opponent controls))$", low)
    if m:
        t2 = parse_target(m.group(2))
        if t2 is None:
            return None
        a = cx.add_target(parse_target(m.group(1)))
        b = cx.add_target(t2)
        return [Effect("bite", {"a": a, "b": b})]
    # ---- draw / discard / life / mill / scry
    m = re.match(r"^(?:(you|target player|target opponent|each player|each opponent) )?draws? (a|an|one|two|three|four|five|x|\d+) cards?(.*)$", low)
    if m and not m.group(3).strip().startswith(("if", "unless", "equal")):
        a = {"n": _amt(m.group(2)), "per": None}
        if m.group(3).strip():
            _, a["per"] = _per(m.group(3))
            if a["per"] is None:
                return None
        if not _who_or_target(m.group(1), cx, a):
            return None
        return [Effect("draw", a)]
    m = re.match(r"^(?:(you|target player|target opponent|each opponent|each player) )?gains? (\d+|x) life(.*)$", low)
    if m:
        a = {"n": _amt(m.group(2)), "per": None}
        if m.group(3).strip():
            _, a["per"] = _per(m.group(3))
            if a["per"] is None:
                return None
        if not _who_or_target(m.group(1), cx, a):
            return None
        return [Effect("gain_life", a)]
    m = re.match(r"^(you|target player|target opponent|each opponent|each player) loses? (\d+|x) life$", low)
    if m:
        a = {"n": _amt(m.group(2))}
        if not _who_or_target(m.group(1), cx, a):
            return None
        return [Effect("lose_life", a)]
    m = re.match(r"^(?:(you|target player|target opponent|each opponent|each player) )?discards? (a|one|two|three|\d+|your hand)(?: cards?)?( at random)?$", low)
    if m:
        n = "all" if m.group(2) == "your hand" else _amt(m.group(2))
        a = {"n": n, "random": bool(m.group(3))}
        if not _who_or_target(m.group(1), cx, a):
            return None
        return [Effect("discard", a)]
    m = re.match(r"^(?:(you|target player|target opponent|each opponent) )?mills? (a|one|two|three|four|five|x|\d+) cards?$", low)
    if m:
        a = {"n": _amt(m.group(2))}
        if not _who_or_target(m.group(1), cx, a):
            return None
        return [Effect("mill", a)]
    m = re.match(r"^(scry|surveil) (\d+)$", low)
    if m:
        return [Effect(m.group(1), {"n": int(m.group(2))})]
    # ---- removal
    m = re.match(r"^destroy (all|each) (.+?)(?:\. they can't be regenerated| they can't be regenerated)?$", low)
    if m:
        f = parse_group(m.group(2))
        return [Effect("destroy", {"group": f})] if f else None
    m = re.match(r"^destroy (target .+?)(?:\. it can't be regenerated)?$", low)
    if m:
        ts = parse_target(m.group(1))
        return [Effect("destroy", {"tgt": cx.add_target(ts)})] if ts else None
    m = re.match(r"^exile (all|each) (.+)$", low)
    if m:
        f = parse_group(m.group(2))
        return [Effect("exile", {"group": f})] if f else None
    m = re.match(r"^exile (target .+?)$", low)
    if m and " until " not in low and " and all " not in low:
        ts = parse_target(m.group(1))
        return [Effect("exile", {"tgt": cx.add_target(ts)})] if ts else None
    m = re.match(r"^return (target .+?) to (?:its|their) owner's hand$", low)
    if m:
        ts = parse_target(m.group(1))
        return [Effect("bounce", {"tgt": cx.add_target(ts)})] if ts else None
    m = re.match(r"^return (all|each) (.+?) to (?:their|its) owners'? hands?$", low)
    if m:
        f = parse_group(m.group(2))
        return [Effect("bounce", {"group": f})] if f else None
    if low == "return ~ to its owner's hand":
        return [Effect("bounce", {"self": True})]
    m = re.match(r"^return (target (?:.+? )?card) from your graveyard to (your hand|the battlefield)$", low)
    if m:
        ts = parse_target(m.group(1).replace(" card", " card in your graveyard"))
        if not ts:
            return None
        return [Effect("return_gy", {"tgt": cx.add_target(ts), "dest": "hand" if "hand" in m.group(2) else "battlefield"})]
    m = re.match(r"^counter (target .*?spell) unless its controller pays \{(\d+)\}$", low)
    if m:
        ts = parse_target(m.group(1))
        return [Effect("counter", {"tgt": cx.add_target(ts), "unless_pay": int(m.group(2))})] if ts else None
    m = re.match(r"^its controller loses (\d+) life$", low)
    if m:
        return [Effect("lose_life", {"n": int(m.group(1)), "who": "tgt_controller", "tgt": 0})]
    m = re.match(r"^counter (target .*?spell(?: with mana value \d+ or (?:greater|less))?)$", low)
    if m:
        ts = parse_target(m.group(1))
        return [Effect("counter", {"tgt": cx.add_target(ts)})] if ts else None
    m = re.match(r"^(tap|untap) (target .+)$", low)
    if m:
        ts = parse_target(m.group(2))
        return [Effect(m.group(1), {"tgt": cx.add_target(ts)})] if ts else None
    m = re.match(r"^(target player|each opponent|each player|target opponent) sacrifices? (a|an|\d+|two) (.+)$", low)
    if m:
        f = parse_filter(m.group(3))
        if not f:
            return None
        who = {"each opponent": "each_opp", "each player": "each"}.get(m.group(1), "tgt")
        a = {"n": _amt(m.group(2)), "filt": f, "who": who}
        if who == "tgt":
            a["tgt"] = cx.add_target(parse_target(m.group(1)))
        return [Effect("edict", a)]
    if low == "sacrifice ~":
        return [Effect("sacrifice_self", {})]
    # ---- tokens
    m = re.match(r"^create (a|an|one|two|three|four|five|x|\d+) (.+?)(?: for each (.+))?$", low)
    if m:
        body = m.group(2)
        flag = None
        fm = re.search(r"(?:,? that's| that are)? ?(?:tapped and )?(attacking|blocking)(?: .*)?$", body)
        if fm and ("attacking" in body or "blocking" in body):
            flag = fm.group(1)
            body = body[:fm.start()].rstrip(", ")
            body = re.sub(r" that's$", "", body)
        e = parse_token(body, _amt(m.group(1)))
        if e is not None and flag:
            e.a["enters"] = flag
        if e is None:
            return None
        if m.group(3):
            f = parse_group(m.group(3))
            if f is None:
                return None
            e.a["per"] = f
        return [e]
    # ---- pump
    m = re.match(r"^(.+?) gets? ([+-]\d+|\+x|-x)/([+-]\d+|\+x|-x)(?: and gains? (.+?))? until end of turn$", low)
    if m:
        t = _tgt_or_group(m.group(1), cx)
        if t is None:
            return None
        dp, dt = m.group(2), m.group(3)
        return [Effect("pump", {"dp": int(dp) if dp[1:].isdigit() else dp,
                                "dt": int(dt) if dt[1:].isdigit() else dt,
                                "kws": tuple(re.findall(ALL_KW, m.group(4) or "")), **t})]
    m = re.match(r"^(.+?) gains? (.+?) until end of turn$", low)
    if m and re.search(ALL_KW, m.group(2)):
        t = _tgt_or_group(m.group(1), cx)
        if t is None:
            return None
        return [Effect("pump", {"dp": 0, "dt": 0, "kws": tuple(re.findall(ALL_KW, m.group(2))), **t})]
    # ---- counters
    m = re.match(r"^put (a|an|one|two|three|four|x|\d+) \+1/\+1 counters? on (.+)$", low)
    if m:
        t = _tgt_or_group(m.group(2), cx)
        return [Effect("addcounter", {"n": _amt(m.group(1)), **t})] if t else None
    # ---- library search
    m = re.match(r"^search your library for (a|an|one|two|up to two|up to three|up to one|three|\d+) (.+?) cards?(?: with mana value (\d+) or (greater|less))?,? "
                 r"(?:then )?(?:and )?(put (?:it|them|that card|those cards) onto the battlefield( tapped)?|"
                 r"reveal (?:it|them|that card|those cards),? (?:then )?put (?:it|them|that card|those cards) into your hand|"
                 r"put (?:it|them|that card|those cards) into your hand|put (?:it|that card) on top of your library)"
                 r"(?:,? then shuffle| and shuffle)?$", low)
    if m:
        n = m.group(1)
        f = parse_search_filter(m.group(2))
        if f is None:
            return None
        if m.group(3):
            if m.group(4) == "greater":
                f.cmc_min = int(m.group(3))
            else:
                f.cmc_max = int(m.group(3))
        dest = "battlefield" if "battlefield" in m.group(5) else ("top" if "top of" in m.group(5) else "hand")
        return [Effect("search", {"n": to_num(n.replace("up to ", "")), "upto": n.startswith("up to"),
                                  "filt": f, "dest": dest, "tapped": bool(m.group(6))})]
    if low in ("shuffle", "shuffle your library"):
        return []
    # ---- mana
    m = re.match(r"^add (.+)$", low)
    if m:
        opts = parse_mana_options(m.group(1))
        return [Effect("mana", {"options": opts})] if opts else None
    return None


def parse_search_filter(what: str) -> Optional[Filter]:
    w = what.strip()
    if w == "basic land":
        return Filter(types={"land"}, basic=True)
    if w == "land":
        return Filter(types={"land"})
    f = Filter()
    lt = {"plains", "island", "swamp", "mountain", "forest"}
    for p in re.split(r"\s+or\s+|,\s*(?:or\s+)?", w):
        p = p.replace("basic ", "").strip()
        if p in lt:
            f.types.add("land")
            f.subtypes.add(p)
        elif p in CARD_TYPES:
            f.types.add(p)
        else:
            sf = parse_filter(p)
            if sf is None:
                return None
            f.types |= sf.types - {"permanent"}
            f.subtypes |= sf.subtypes
    if f.subtypes and not f.types:
        f.types = {"land"}
    return f if (f.types or f.subtypes) else None


def parse_mana_options(s: str):
    s = s.strip().rstrip(".").lower()
    s = re.sub(r"\. spend this mana only.*$", "", s)
    if s in ("one mana of any color", "one mana of any one color", "one mana of any type"):
        return ["W", "U", "B", "R", "G"]
    if "color identity" in s and "any color" in s:
        return ["CMD"]
    if re.fullmatch(r"(\{[wubrgc]\})+(?: or (\{[wubrgc]\})+)*", s):
        return ["".join(re.findall(r"[wubrgc]", alt)).upper() for alt in s.split(" or ")]
    m = re.fullmatch(r"\{([wubrgc])\}, \{([wubrgc])\}, or \{([wubrgc])\}", s)
    if m:
        return [x.upper() for x in m.groups()]
    return None


# ----------------------------------------------------------- ability parsing

def _upper_syms(s: str) -> str:
    return re.sub(r"\{([^}]+)\}", lambda m: "{" + m.group(1).upper() + "}", s)


def parse_cost(s: str) -> Optional[ActCost]:
    c = ActCost()
    for part in [p.strip() for p in re.split(r",(?![^{]*\})", s)]:
        pl = part.lower()
        if pl == "{t}":
            c.tap = True
        elif re.fullmatch(r"(\{[^}]+\})+", part):
            mc = ManaCost.parse(part)
            c.mana = ManaCost(c.mana.generic + mc.generic, c.mana.pips + mc.pips,
                              c.mana.hybrid + mc.hybrid, c.mana.phyrexian + mc.phyrexian, c.mana.x + mc.x)
        elif pl == "sacrifice ~":
            c.sac_self = True
        elif re.fullmatch(r"pay (\d+) life", pl):
            c.life += int(re.findall(r"\d+", pl)[0])
        elif re.fullmatch(r"discard (a|one) card", pl):
            c.discard += 1
        elif pl.startswith("sacrifice a"):
            f = parse_filter(re.sub(r"^sacrifice an? ", "", pl))
            if f is None:
                return None
            c.sac_filter = f
        elif pl == "exile ~ from your graveyard":
            c.exile_self = True
        elif re.fullmatch(r"[+-]\d+|[+-]x|0", pl):
            if "x" in pl:
                c.loyalty_x = True
                c.loyalty = 0
            else:
                c.loyalty = int(pl.replace("+", ""))
        else:
            return None
    return c


def _is_cost_like(s: str) -> bool:
    return bool(re.match(r"^(\{|sacrifice|pay |discard|[+-]\d|[+-]x|0$|exile ~ from)", s.strip().lower()))


def strip_reminders(t: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", t)


def normalize(text: str, d) -> str:
    t = (text or "").replace("−", "-").replace("–", "-").replace("’", "'")
    t = strip_reminders(t)
    nm = d.name.split(" // ")[0]
    t = t.replace(nm, "~")
    if "," in nm:
        t = t.replace(nm.split(",")[0], "~")
    t = re.sub(r"\bthis (creature|artifact|enchantment|land|permanent|planeswalker|equipment|vehicle|aura|spell|card)\b",
               "~", t, flags=re.I)
    return t


def _spell_trig(what, who):
    f = Filter()
    what = what.strip()
    if what not in ("", "spell"):
        for w in re.split(r"\s+or\s+|\s+", what):
            if w in CARD_TYPES:
                f.types.add(w)
            elif w == "noncreature":
                f.nontypes.add("creature")
            elif w in COLOR_WORDS:
                f.colors.add(COLOR_WORDS[w])
            else:
                return None
    return Trigger("cast", who, f if (f.types or f.nontypes or f.colors) else None)


_PHASE = {"upkeep": "upkeep", "end step": "end_step", "draw step": "draw_step",
          "precombat main phase": "main1", "combat": "begin_combat", "postcombat main phase": "main2"}
_OWNER = {"your": "you", "each": "each", "each opponent's": "opp", "the next": "you"}

TRIGGER_PATTERNS = [
    (r"^(?:when|whenever) ~ enters(?: the battlefield)?(?: tapped)?$", lambda m: Trigger("etb", "self")),
    (r"^(?:when|whenever) ~ dies$", lambda m: Trigger("dies", "self")),
    (r"^(?:when|whenever) ~ leaves the battlefield$", lambda m: Trigger("leaves", "self")),
    (r"^whenever ~ attacks(?: or blocks)?$", lambda m: Trigger("attacks|blocks" if "blocks" in m.string else "attacks", "self")),
    (r"^whenever ~ blocks(?: a creature)?$", lambda m: Trigger("blocks", "self")),
    (r"^(?:when|whenever) ~ enters(?: the battlefield)? or attacks$", lambda m: Trigger("etb|attacks", "self")),
    (r"^(?:when|whenever) ~ enters(?: the battlefield)? or dies$", lambda m: Trigger("etb|dies", "self")),
    (r"^(?:when|whenever) ~ attacks or dies$", lambda m: Trigger("attacks|dies", "self")),
    (r"^(?:when|whenever) ~ dies or is put into exile$", lambda m: Trigger("dies|leaves", "self")),
    (r"^whenever ~ becomes blocked(?: by a creature)?$", lambda m: Trigger("blocked", "self")),
    (r"^whenever ~ is dealt damage$", lambda m: Trigger("damaged", "self")),
    (r"^whenever ~ attacks and isn't blocked$", lambda m: Trigger("unblocked", "self")),
    (r"^whenever ~ blocks or becomes blocked(?: by a creature)?$", lambda m: Trigger("blocks|blocked", "self")),
    (r"^whenever ~ deals combat damage to a creature$", lambda m: Trigger("combat_damage_creature", "self")),
    (r"^(?:when|whenever) ~ is put into a graveyard from the battlefield$", lambda m: Trigger("dies", "self")),
    (r"^(?:when|whenever) you cast ~$", lambda m: Trigger("cast", "self")),
    (r"^whenever you cast your (second|third) spell each turn$", lambda m: Trigger("cast", "you", nth=2 if m.group(1) == "second" else 3)),
    (r"^whenever (enchanted|equipped) creature (attacks|dies)$", lambda m: Trigger(m.group(2), m.group(1))),
    (r"^whenever (enchanted|equipped) creature deals combat damage to a player$", lambda m: Trigger("combat_damage_player", m.group(1))),
    (r"^when (enchanted|equipped) creature dies$", lambda m: Trigger("dies", m.group(1))),
    (r"^whenever (?!~)(.+?) deals combat damage to a player$", "combat_damage_player"),
    (r"^whenever a player casts (?:a|an) (.+?) spell$", lambda m: _spell_trig(m.group(1), "any")),
    (r"^whenever a player casts a spell$", lambda m: Trigger("cast", "any")),
    (r"^whenever an opponent casts a spell$", lambda m: Trigger("cast", "opp")),
    (r"^whenever a player draws a card$", lambda m: Trigger("draw", "any")),
    (r"^whenever a player gains life$", lambda m: Trigger("lifegain", "any")),
    (r"^whenever an opponent gains life$", lambda m: Trigger("lifegain", "opp")),
    (r"^whenever you draw your (?:first|second) card each turn$", lambda m: Trigger("draw", "you")),
    (r"^at the beginning of combat on your turn$", lambda m: Trigger("begin_combat", "self", step_owner="you")),
    (r"^at the beginning of (?:each|the) end step$", lambda m: Trigger("end_step", "self", step_owner="each")),
    (r"^at the beginning of each player's (upkeep|draw step)$", lambda m: Trigger(_PHASE[m.group(1)], "self", step_owner="each")),
    (r"^at the beginning of (?:an opponent's|each opponent's) (upkeep|end step|draw step)$", lambda m: Trigger(_PHASE[m.group(1)], "self", step_owner="opp")),
    (r"^at the beginning of your (first|second) main phase$", lambda m: Trigger("main1" if m.group(1) == "first" else "main2", "self", step_owner="you")),
    (r"^at the beginning of (?:the )?(?:each )?combat(?: on (?:each )?(?:player's|opponent's) turn)?$", lambda m: Trigger("begin_combat", "self", step_owner="each")),
    (r"^whenever ~ deals (?:combat )?damage to (?:a player|an opponent)$", lambda m: Trigger("combat_damage_player", "self")),
    (r"^at the beginning of (your|each|each opponent's|the next) (upkeep|end step|draw step|precombat main phase|combat|postcombat main phase)(?: on the turn)?$",
     lambda m: Trigger(_PHASE[m.group(2)], "self", step_owner=_OWNER[m.group(1)])),
    (r"^whenever you cast (?:a|an) (.+?) spell$", lambda m: _spell_trig(m.group(1), "you")),
    (r"^whenever an opponent casts (?:a|an) (.+?) spell$", lambda m: _spell_trig(m.group(1), "opp")),
    (r"^whenever you cast a spell$", lambda m: Trigger("cast", "you")),
    (r"^whenever you gain life$", lambda m: Trigger("lifegain", "you")),
    (r"^whenever you draw a card$", lambda m: Trigger("draw", "you")),
    (r"^whenever an opponent draws a card$", lambda m: Trigger("draw", "opp")),
    (r"^whenever you attack$", lambda m: Trigger("attack_declared", "you")),
    (r"^(?:when|whenever) (.+?) enters(?: the battlefield)?(?: under your control)?$", "etb"),
    (r"^whenever (.+?) dies$", "dies"),
    (r"^whenever (.+?) attacks$", "attacks"),
    (r"^whenever (.+?) leaves the battlefield$", "leaves"),
]


def parse_trigger_clause(cond: str) -> Optional[Trigger]:
    cond = cond.strip().lower()
    for pat, b in TRIGGER_PATTERNS:
        m = re.match(pat, cond)
        if not m:
            continue
        if callable(b):
            return b(m)
        f = parse_filter(m.group(1))
        if f is None:
            return None
        if "under your control" in cond and f.controller == "any":
            f.controller = "you"
        if b == "combat_damage_player":
            return Trigger(b, "you" if f.controller == "you" else "any", f)
        return Trigger(b, "any", f)
    return None


def split_effect_sentences(body: str) -> list:
    body = re.sub(r"\s+", " ", body.strip())
    parts = re.split(r"(?<=\.)\s+(?=[A-Z~])", body)
    return [p for p in (x.strip() for x in parts) if p]


_NUMS = r"(a|an|one|two|three|four|five|six|seven|x|\d+)"


def _parse_body_patterns(body: str, cx: Ctx):
    """Whole-body templates that span sentences (look-at-top, may-pay...)."""
    low = re.sub(r"\s+", " ", body.strip()).lower().replace(cx.name.lower(), "~").rstrip(". ")
    m = re.match(r"^you may pay (\{[^}]+\}+)\. if you do, (.+)$", low)
    if m:
        cost = ManaCost.parse(m.group(1).upper())
        rest = parse_sentence(m.group(2), cx)
        if rest is None:
            return None
        e = Effect("pay", {"cost": cost}, optional=True)
        for r in rest:
            r.if_you_do = True
        return [e] + rest
    m = re.match(r"^you may (sacrifice (?:a|an|another) (.+?)|discard a card|pay (\d+) life)\. if you do, (.+)$", low)
    if m:
        rest = parse_sentence(m.group(4), cx)
        if rest is None:
            return None
        if m.group(1).startswith("sacrifice"):
            f = parse_filter(m.group(2))
            if f is None:
                return None
            f.other = "another" in m.group(1)
            e = Effect("paycost", {"kind": "sacrifice", "filt": f}, optional=True)
        elif m.group(1).startswith("discard"):
            e = Effect("paycost", {"kind": "discard"}, optional=True)
        else:
            e = Effect("paycost", {"kind": "life", "n": int(m.group(3))}, optional=True)
        for r in rest:
            r.if_you_do = True
        return [e] + rest
    m = re.match(r"^(?:you may )?pay (\{[^}]+\}+)\. if you do, (.+)$", low)
    if m:
        return _parse_body_patterns("you may pay " + m.group(1) + ". if you do, " + m.group(2), cx)
    m = re.match(r"^look at the top " + _NUMS + r" cards? of your library\. you may (?:reveal )?(?:a|an|one) (.+?) cards? "
                 r"from among them(?: and put (?:it|that card) into your hand| and put it onto the battlefield( tapped)?)?\.? ?"
                 r"(?:put|and put)? ?(?:the rest|all the rest|them) (?:on the bottom of your library in (?:a random|any) order|into your graveyard)$", low)
    if m is None:
        m = re.match(r"^look at the top " + _NUMS + r" cards? of your library\. you may reveal (?:a|an|one) (.+?) card from among them\. "
                     r"put (?:that card|it) into your hand and the rest on the bottom of your library in (?:a random|any) order$", low)
    if m:
        f = parse_search_filter(m.group(2))
        if f is None:
            return None
        dest = "battlefield" if "onto the battlefield" in low else "hand"
        rest = "graveyard" if "into your graveyard" in low else "bottom"
        return [Effect("look", {"n": to_num(m.group(1)), "filt": f, "dest": dest, "rest": rest,
                                "tapped": "tapped" in low})]
    m = re.match(r"^look at the top " + _NUMS + r" cards? of your library\. put (one|two|a|an|\d+) (?:of them|of those cards) into your hand and "
                 r"the (?:rest|other|others) (?:on the bottom of your library in (?:a random|any) order|into your graveyard)$", low)
    if m:
        return [Effect("look", {"n": to_num(m.group(1)), "filt": None, "dest": "hand", "take": to_num(m.group(2)),
                                "rest": "graveyard" if "graveyard" in low else "bottom"})]
    m = re.match(r"^look at the top " + _NUMS + r" cards? of your library\. you may reveal (?:a|an) (.+?) card from among them(?: and put (?:it|that card) into your hand)?\. "
                 r"put the rest on the bottom of your library in (?:a random|any) order$", low)
    if m:
        f = parse_search_filter(m.group(2))
        if f is not None:
            return [Effect("look", {"n": to_num(m.group(1)), "filt": f, "dest": "hand", "rest": "bottom"})]
    return None


def parse_effect_body(body: str, name: str):
    cx = Ctx(name)
    effects: list = []
    complete = True
    try:
        pre = _parse_body_patterns(body, cx)
    except Exception:
        pre = None
    if pre is not None:
        return pre, cx.targets, True
    for sent in split_effect_sentences(body):
        try:
            r = parse_sentence(sent, cx)
        except Exception:
            r = None
        if r is None:
            complete = False
            _note("effect", sent)
        else:
            effects += r
    return effects, cx.targets, complete


def _fully_understood(abs_) -> bool:
    return all(a.complete for a in abs_ if not (a.kind == "keyword" and a.complete)) and not any(
        a.kind == "static" and not a.complete for a in abs_)


def parse_card(d) -> list:
    """XMage's hand-written class model wins when we have a translation of it (see mtgengine/xm);
    otherwise the Oracle-text template parser reads the card."""
    _CUR[0] = d.name
    if FAIL_LOG is None:
        try:
            from .xm.overlay import lookup
            ov = lookup(d.name)
        except Exception:
            ov = None
        if ov:
            return ov
    try:
        return _parse_card(d)
    except Exception:
        return [Ability("keyword", text=d.text, complete=False)]


def _parse_card(d) -> list:
    text = normalize(d.text, d)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    types = d.types
    if ("instant" in types or "sorcery" in types) and any(ln.startswith("•") for ln in lines):
        return [_parse_modal(lines, d)]
    out: list[Ability] = []
    spell = "instant" in types or "sorcery" in types
    for ln in lines:
        if ln.startswith("//"):
            break
        if spell and not _is_keyword_line(ln):
            continue            # spell text is parsed as one body below
        out.extend(_parse_line(ln, d))
    if spell:
        out = [a for a in out if a.kind == "keyword"]
        out.append(_spell_from_lines(lines, d))
    return out


def _spell_from_lines(lines, d) -> Ability:
    body = " ".join(ln for ln in lines if not _is_keyword_line(ln))
    body = re.sub(r"^[A-Z][A-Za-z' ]+ — ", "", body)
    effs, tg, ok = parse_effect_body(body, d.name)
    return Ability("spell", text=body, effects=effs, targets=tg, complete=ok and bool(effs),
                   sorcery="sorcery" in d.types)


def _parse_modal(lines, d) -> Ability:
    head = [ln for ln in lines if not ln.startswith("•")][0]
    modes, ok = [], True
    for ln in lines:
        if ln.startswith("•"):
            e, t, c = parse_effect_body(ln.lstrip("• ").strip(), d.name)
            ok = ok and c
            modes.append((e, t))
    mm = re.search(r"choose (one or both|one or more|up to two|up to one|two|one)", head.lower())
    pick = {"one": 1, "two": 2, "up to one": 1, "up to two": 2, "one or both": 2,
            "one or more": 2}.get(mm.group(1) if mm else "one", 1)
    return Ability("spell", text=head, modes=modes, complete=ok and bool(modes),
                   sorcery="sorcery" in d.types, pick=pick)


_KW_PREFIX = (r"^(kicker|flashback|cycling|equip|enchant|ward|protection|affinity|convoke|storm|cascade|buyback|"
              r"escape|madness|entwine|replicate|splice|overload|spectacle|morph|bestow|echo|cumulative upkeep)")


def _is_keyword_line(ln) -> bool:
    low = ln.lower().rstrip(".")
    if re.match(_KW_PREFIX, low):
        return True
    return all(p.strip() in SIMPLE_KW for p in re.split(r"[,;]", low))


def _parse_line(ln: str, d) -> list:
    l = ln.strip()
    if l.endswith(".") and l.count(". ") == 0:
        l = l[:-1]
    m = re.match(r"^([A-Z][A-Za-z' ]+) — (.*)$", l)
    if m and not re.match(r"^(Choose|Equip|Ward|Cycling)", l):
        l = m.group(2)
    low = l.lower()
    if all(p.strip() in SIMPLE_KW for p in re.split(r"[,;]", low.rstrip("."))):
        return [Ability("keyword", text=p.strip(), keyword=p.strip())
                for p in re.split(r"[,;]", low.rstrip("."))]
    m = re.match(r"^equip (\{[^}]+\}+)$", low)
    if m:
        a = Ability("activated", text=l, cost=ActCost(mana=ManaCost.parse(m.group(1).upper())),
                    sorcery=True, equip=True)
        a.targets = [TargetSpec(filt=Filter(types={"creature"}, controller="you"), desc="creature you control")]
        a.effects = [Effect("attach", {"tgt": 0})]
        return [a]
    m = re.match(r"^enchant (.+)$", low)
    if m:
        f = parse_filter(m.group(1))
        return [Ability("keyword", text=low, keyword="enchant", aura=f or Filter(types={"permanent"}),
                        complete=f is not None)]
    m = re.match(r"^ward (\{[^}]+\}+|\d+)$", low)
    if m:
        n = ManaCost.parse(m.group(1).upper()).cmc if "{" in m.group(1) else int(m.group(1))
        return [Ability("keyword", text=low, keyword="ward", static=Static("ward", n=n))]
    m = re.match(r"^protection from (.+)$", low)
    if m:
        return [Ability("keyword", text=low, keyword="protection:" + m.group(1))]
    m = re.match(r"^cycling (\{[^}]+\}+)$", low)
    if m:
        return [Ability("activated", text=l, cost=ActCost(mana=ManaCost.parse(m.group(1).upper())),
                        zone="hand", effects=[Effect("cycle", {})])]
    m = re.match(r"^kicker ((?:\{[^}]+\})+)(?: \(.*\))?$", low)
    if m:
        return [Ability("keyword", text=low, keyword="kicker", cost=ActCost(mana=ManaCost.parse(m.group(1).upper())))]
    m = re.match(r"^flashback ((?:\{[^}]+\})+)(?: \(.*\))?$", low)
    if m:
        return [Ability("keyword", text=low, keyword="flashback", cost=ActCost(mana=ManaCost.parse(m.group(1).upper())))]
    m = re.match(r"^~ costs \{(\d+)\} less to cast(?: if (.+))?$", low)
    if m:
        cnd = parse_condition(m.group(2)) if m.group(2) else None
        if not m.group(2) or cnd is not None:
            return [Ability("static", text=l, static=Static("cost_reduce_self", n=int(m.group(1)), cnd=cnd))]
    m = re.match(r"^(.*?) ?spells you cast cost \{(\d+)\} less to cast$", low)
    if m:
        f = _spell_filter(m.group(1))
        if f is not None:
            return [Ability("static", text=l, static=Static("cost_reduce", f, n=int(m.group(2))))]
    m = re.match(r"^(.*?) ?spells (your opponents cast |opponents cast )?cost \{(\d+)\} more to cast$", low)
    if m:
        f = _spell_filter(m.group(1))
        if f is not None:
            return [Ability("static", text=l, static=Static("cost_tax", f, n=int(m.group(3)),
                                                              scope="opp" if m.group(2) else "each"))]
    if re.match(r"^(kicker|flashback|buyback|storm|cascade|convoke|affinity|madness|escape|morph|bestow|overload|"
                r"entwine|replicate|echo|cumulative upkeep|crew|fabricate|embalm|eternalize|unearth|prowl|"
                r"suspend|rebound|miracle|dredge|transmute|forecast|devoid|partner|companion|more than meets)", low):
        return [Ability("keyword", text=low, keyword=low.split(" ")[0], complete=False)]
    if re.match(r"^~ enters(?: the battlefield)? tapped\.?$", low):
        return [Ability("static", text=l, static=Static("etb_tapped"))]
    m = re.match(r"^~ enters(?: the battlefield)? tapped unless (.+)$", low)
    if m:
        return [Ability("static", text=l, static=Static("etb_tapped_unless", cond=m.group(1)))]
    m = re.match(r"^as ~ enters(?: the battlefield)?, you may pay (\d+) life\. if you don't, it enters tapped\.?$", low)
    if m:
        return [Ability("static", text=l, static=Static("shock", n=int(m.group(1))))]
    m = re.match(r"^~ enters(?: the battlefield)? with (a|an|one|two|three|four|five|x|\d+) \+1/\+1 counters? on it$", low)
    if m:
        return [Ability("static", text=l, static=Static("etb_counters", n=to_num(m.group(1))))]
    m = re.match(r"^(enchanted|equipped) creature (?:gets ([+-]\d+)/([+-]\d+))?(?: ?and ?)?(?:has (.+))?$", low)
    if m:
        kws = tuple(re.findall(ALL_KW, m.group(4) or ""))
        return [Ability("static", text=l, complete=not (m.group(4) and not kws),
                        static=Static("buff", scope=m.group(1), dp=int(m.group(2) or 0),
                                      dt=int(m.group(3) or 0), kws=kws))]
    m = re.match(r"^(.+?) get ([+-]\d+)/([+-]\d+)(?: and have (.+))?$", low)
    if m:
        f = parse_group(m.group(1))
        if f is not None:
            kws = tuple(re.findall(ALL_KW, m.group(4) or ""))
            return [Ability("static", text=l, static=Static("buff", f, int(m.group(2)), int(m.group(3)), kws))]
    m = re.match(r"^(.+?) (?:have|has) ((?:" + ALL_KW[1:-1] + r")(?:(?:,| and|, and) (?:" + ALL_KW[1:-1] + r"))*)$", low)
    if m and not low.startswith("~"):
        f = parse_group(m.group(1))
        if f is not None:
            return [Ability("static", text=l, static=Static("buff", f, 0, 0, tuple(re.findall(ALL_KW, m.group(2)))))]
    m = re.match(r"^(creature |noncreature |artifact |enchantment |instant |sorcery )?spells you cast cost \{(\d+)\} less to cast$", low)
    if m:
        f = Filter()
        if m.group(1):
            t = m.group(1).strip()
            if t.startswith("non"):
                f.nontypes.add(t[3:])
            else:
                f.types.add(t)
        return [Ability("static", text=l, static=Static("cost_reduce", f, n=int(m.group(2))))]
    m = re.match(r"^(.+?): add (.+)$", low)
    if m and _is_cost_like(m.group(1)):
        cost = parse_cost(_upper_syms(m.group(1)))
        opts = parse_mana_options(m.group(2))
        if cost is not None and opts is not None and cost.loyalty is None:
            return [Ability("mana", text=l, cost=cost, mana=opts)]
    cs = _cond_static(low)
    if cs is not None:
        return [Ability("static", text=l, static=cs)]
    sk = _static_keyword(low)
    if sk:
        return [Ability("keyword", text=l, keyword=k) for k in sk]
    m = re.match(r"^(when|whenever|at) ", l, flags=re.I)
    if m:
        parts = l.split(", ")
        for i in range(1, len(parts)):
            cond, eff = ", ".join(parts[:i]), ", ".join(parts[i:])
            tr = parse_trigger_clause(cond)
            if tr is not None:
                optional = eff.lower().startswith("you may ")
                effs, tg, ok = parse_effect_body(_cap(eff), d.name)
                return [Ability("triggered", text=l, trigger=tr, effects=effs, targets=tg,
                                complete=ok and bool(effs), optional=optional)]
        _note("trigger", l.split(", ")[0])
        return [Ability("triggered", text=l, complete=False, trigger=Trigger("unknown", "self"))]
    m = re.match(r"^([^:]+): (.+)$", l)
    if m and _is_cost_like(m.group(1)):
        cost = parse_cost(_upper_syms(m.group(1)))
        if cost is not None:
            body, flags, restr_ok = _strip_restrictions(m.group(2))
            effs, tg, ok = parse_effect_body(_cap(body), d.name)
            ab = Ability("activated", text=l, cost=cost, effects=effs, targets=tg,
                         complete=ok and bool(effs) and restr_ok)
            ab.sorcery = cost.loyalty is not None or flags.get("sorcery", False)
            ab.once_turn = flags.get("once", False)
            ab.own_turn = flags.get("own_turn", False)
            return [ab]
    _note("static", l)
    return [Ability("static", text=l, complete=False)]


_RESTR = [
    (r"activate (?:this ability )?only as a sorcery", "sorcery"),
    (r"activate (?:this ability )?only any time you could cast a sorcery", "sorcery"),
    (r"activate (?:this ability )?only during your turn", "own_turn"),
    (r"activate (?:this ability )?only once each turn", "once"),
    (r"activate (?:this ability )?no more than once each turn", "once"),
    (r"activate (?:this ability )?only once", "once"),
]


def _strip_restrictions(body: str):
    """Pull 'Activate only ...' sentences out of an ability body -> (body, flags, all_understood)."""
    flags, ok = {}, True
    keep = []
    for sent in re.split(r"(?<=\.)\s+", body.strip()):
        low = sent.lower().rstrip(".").strip()
        if low.startswith("activate "):
            hit = False
            for pat, f in _RESTR:
                if re.fullmatch(pat, low):
                    flags[f] = True
                    hit = True
            if not hit:
                m = re.fullmatch(r"activate (?:this ability )?only (?:as a sorcery|any time you could cast a sorcery) and only once each turn", low)
                if m:
                    flags["sorcery"] = flags["once"] = True
                    hit = True
            if not hit:
                ok = False
                _note("effect", sent)
            continue
        keep.append(sent)
    return " ".join(keep), flags, ok


def _static_keyword(low: str):
    low = low.rstrip(".").strip()
    low = re.sub(r"^this (?:creature|permanent|spell)\b", "~", low)
    tbl = {"~ can't block": ["cant_block"], "~ can't attack": ["cant_attack"],
           "~ can't attack or block": ["cant_attack", "cant_block"],
           "~ can't block or be blocked": ["cant_block", "unblockable"],
           "~ can't be blocked": ["unblockable"], "~ can't be countered": ["uncounterable"],
           "~ attacks each combat if able": ["must_attack"], "~ attacks each turn if able": ["must_attack"],
           "~ attacks each combat if able and can't block": ["must_attack", "cant_block"],
           "~ can't attack alone": [], "changeling": ["changeling"]}
    if low in tbl and tbl[low]:
        return tbl[low]
    if low in LANDWALKS:
        return [low]
    return None


def _spell_filter(words: str):
    """'creature' / 'noncreature' / 'white' / 'dragon' / 'instant and sorcery' ... -> Filter, or None."""
    words = words.strip()
    f = Filter()
    if not words:
        return f
    subs = known_subtypes()
    for w in re.split(r"\s+(?:and|or)\s+|\s+", words):
        if w in CARD_TYPES:
            f.types.add(w)
        elif w.startswith("non") and w[3:] in CARD_TYPES:
            f.nontypes.add(w[3:])
        elif w in COLOR_WORDS:
            f.colors.add(COLOR_WORDS[w])
        elif _singular(w) in subs:
            f.subtypes.add(_singular(w))
        else:
            return None
    return f


def parse_condition(c: str):
    """Small condition grammar for 'as long as ...' / 'during your turn' statics."""
    c = c.strip().lower().rstrip(".").replace("it's ", "it is ")
    if c in ("it is your turn", "during your turn", "your turn"):
        return ("turn_you",)
    if c in ("it is not your turn", "it isn't your turn", "during an opponent's turn"):
        return ("turn_opp",)
    m = re.fullmatch(r"you control (?:a|an|another|at least one) (.+)", c)
    if m:
        f = parse_filter(m.group(1))
        if f is not None:
            f.other = f.other or "another" in c
            return ("control", f)
    m = re.fullmatch(r"you have (\d+) or more life", c)
    if m:
        return ("life_ge", int(m.group(1)))
    m = re.fullmatch(r"you have (\d+) or less life", c)
    if m:
        return ("life_le", int(m.group(1)))
    m = re.fullmatch(r"(?:~|it) is (attacking|blocking|tapped|untapped)", c)
    if m:
        return (m.group(1),)
    m = re.fullmatch(r"(?:~|it) is (?:attacking|blocking) or blocking", c)
    if re.fullmatch(r"(?:~|it) is attacking or blocking", c):
        return ("in_combat",)
    m = re.fullmatch(r"(?:~|it) has (?:a|an|one or more) \+1/\+1 counters? on it", c)
    if m:
        return ("counter", "+1/+1")
    m = re.fullmatch(r"you control no other creatures", c)
    if m:
        return ("alone",)
    m = re.fullmatch(r"an opponent controls (?:a|an) (.+)", c)
    if m:
        f = parse_filter(m.group(1))
        if f is not None:
            return ("opp_control", f)
    m = re.fullmatch(r"there are (\d+) or more cards in your graveyard", c)
    if m:
        return ("gy_ge", int(m.group(1)))
    m = re.fullmatch(r"you have (\d+) or more cards in hand", c)
    if m:
        return ("hand_ge", int(m.group(1)))
    return None


def _cond_static(low: str):
    """'as long as C, ~ gets/has X' | '~ gets/has X as long as C' | 'during your turn, ~ gets/has X'."""
    cond = body = None
    m = re.match(r"^as long as (.+?), (~ .+)$", low)
    if m:
        cond, body = m.group(1), m.group(2)
    else:
        m = re.match(r"^(~ .+?) (?:as long as|if|while) (.+)$", low)
        if m:
            body, cond = m.group(1), m.group(2)
        else:
            m = re.match(r"^during your turn, (~ .+)$", low)
            if m:
                cond, body = "your turn", m.group(1)
    if not cond:
        return None
    cnd = parse_condition(cond)
    if cnd is None:
        return None
    b = re.match(r"^~ (?:gets ([+-]\d+)/([+-]\d+))?(?: and )?(?:has (.+))?$", body.rstrip("."))
    if not b or not (b.group(1) or b.group(3)):
        return None
    kws = tuple(re.findall(ALL_KW, b.group(3) or ""))
    if b.group(3) and not kws:
        return None
    return Static("buff", None, int(b.group(1) or 0), int(b.group(2) or 0), kws, scope="self", cnd=cnd)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def coverage(d) -> tuple[int, int]:
    """(understood abilities, total abilities that need understanding)."""
    abs_ = [a for a in d.abilities if not (a.kind == "keyword" and a.complete)]
    bad = [a for a in abs_ if not a.complete]
    return len(abs_) - len(bad), len(abs_)
