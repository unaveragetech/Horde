"""XMage class model -> this engine's Ability / Effect / Trigger / Static structures.

`translate_card(source, card_def)` reads a parsed XMage card (see jparse.py) and builds the same objects
the English template parser builds. XMage's own classes are the vocabulary: every class we know is listed in
a registry below, and *any* class, argument shape, chain call or filter predicate we don't know raises
`Unsupported`, so a card is only ever taken over when every piece of it is understood.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..abilities import (Ability, ActCost, Effect, Filter, Static, TargetSpec, Trigger, parse_token)
from ..cards import ManaCost
from .jparse import Node, parse_expr, parse_card_source

XMAGE_ROOT = Path(os.environ.get("XMAGE_ROOT", Path(__file__).resolve().parents[4] / "xmage_ref" / "mage"))


class Unsupported(Exception):
    pass


def bad(why):
    raise Unsupported(why)


# ------------------------------------------------------------------ small helpers
KEYWORD_CLASSES = {
    "FlyingAbility": "flying", "FirstStrikeAbility": "first strike", "DoubleStrikeAbility": "double strike",
    "DeathtouchAbility": "deathtouch", "LifelinkAbility": "lifelink", "TrampleAbility": "trample",
    "VigilanceAbility": "vigilance", "HasteAbility": "haste", "ReachAbility": "reach", "MenaceAbility": "menace",
    "HexproofAbility": "hexproof", "IndestructibleAbility": "indestructible", "DefenderAbility": "defender",
    "FlashAbility": "flash", "ShroudAbility": "shroud", "InfectAbility": "infect", "WitherAbility": "wither",
    "FearAbility": "fear", "IntimidateAbility": "intimidate", "ShadowAbility": "shadow", "SkulkAbility": "skulk",
    "ProwessAbility": "prowess", "UndyingAbility": "undying", "PersistAbility": "persist",
    "ExaltedAbility": "exalted", "HorsemanshipAbility": "horsemanship", "ChangelingAbility": "changeling",
    "IslandwalkAbility": "islandwalk", "SwampwalkAbility": "swampwalk", "MountainwalkAbility": "mountainwalk",
    "ForestwalkAbility": "forestwalk", "PlainswalkAbility": "plainswalk",
    "CantBlockAbility": "cant_block", "CantAttackAbility": "cant_attack",
}
DURATION_EOT = {"Duration.EndOfTurn"}
DURATION_STATIC = {"Duration.WhileOnBattlefield", "Duration.WhileInGraveyard"}
CONTROLLER = {"TargetController.YOU": "you", "TargetController.OPPONENT": "opp", "TargetController.NOT_YOU": "opp", "TargetController.ANY": "each",
              "TargetController.EACH_PLAYER": "each"}


class _Env:
    env: dict = {}


ENV_NODES = _Env()


def head(n: Node) -> str:
    return n.name if n.kind in ("new", "call", "name") else n.kind


def lit(n: Node):
    if n.kind != "lit":
        bad(f"not a literal: {n!r}")
    return n.value


def chain_ok(n: Node, allowed=("concatBy", "setText", "addHint", "withFlavorWord", "setAbilityWord", "setRuleVisible",
                                "withRuleTextReplacement", "withFlavor", "setRuleAtTheTop", "setTriggerPhrase",
                                "setReplaceRuleText", "setRuleVisibleOnly", "withRuleTextReplacement")):
    for m, a in n.chain:
        if m not in allowed:
            bad(f"unsupported chain call .{m}")


# ------------------------------------------------------------------ dynamic values -> (n, per)
def amount(n: Node):
    """An int, a DynamicValue, or X -> (amount, per-filter)."""
    if n.kind == "lit" and isinstance(n.value, int):
        return n.value, None
    if n.kind == "name" and n.name in ENV_NODES.env and isinstance(ENV_NODES.env[n.name], Node):
        return amount(ENV_NODES.env[n.name])
    h = head(n)
    if n.kind == "name" and h == "StaticValue" and n.chain and n.chain[0][0] == "get":
        return lit(n.chain[0][1][0]), None
    if n.kind == "name" and h.startswith("GetXValue") or (n.kind == "name" and h == "ManacostVariableValue"):
        return "X", None
    if h in ("PermanentsOnBattlefieldCount", "PermanentsYouControlCount") and n.args:
        f = filt(n.args[0])
        mult = 1
        if len(n.args) > 1 and n.args[1].kind == "lit" and isinstance(n.args[1].value, int):
            mult = n.args[1].value
        return mult, f
    if n.kind == "name" and h in ("SourcePermanentPowerValue",):
        return "power", None
    bad(f"dynamic value {h}")


# ------------------------------------------------------------------ filters
STATIC_FILTERS = {
    "FILTER_PERMANENT_CREATURE": Filter(types={"creature"}),
    "FILTER_PERMANENT_CREATURES": Filter(types={"creature"}),
    "FILTER_CONTROLLED_CREATURE": Filter(types={"creature"}, controller="you"),
    "FILTER_CONTROLLED_CREATURES": Filter(types={"creature"}, controller="you"),
    "FILTER_CONTROLLED_PERMANENT": Filter(types={"permanent"}, controller="you"),
    "FILTER_OPPONENTS_PERMANENT_CREATURE": Filter(types={"creature"}, controller="opp"),
    "FILTER_OPPONENTS_PERMANENT_CREATURES": Filter(types={"creature"}, controller="opp"),
    "FILTER_PERMANENT": Filter(types={"permanent"}),
    "FILTER_PERMANENT_ARTIFACT": Filter(types={"artifact"}),
    "FILTER_PERMANENT_ENCHANTMENT": Filter(types={"enchantment"}),
    "FILTER_PERMANENT_LAND": Filter(types={"land"}),
    "FILTER_LAND": Filter(types={"land"}),
    "FILTER_PERMANENT_PLANESWALKER": Filter(types={"planeswalker"}),
    "FILTER_ANOTHER_CREATURE_YOU_CONTROL": Filter(types={"creature"}, controller="you", other=True),
    "FILTER_CREATURE_TOKEN": Filter(types={"creature"}, token=True),
    "FILTER_ATTACKING_CREATURE": Filter(types={"creature"}, attacking=True),
    "FILTER_CARD_BASIC_LAND": Filter(types={"land"}, basic=True),
    "FILTER_CARD_LAND": Filter(types={"land"}),
    "FILTER_CARD_CREATURE": Filter(types={"creature"}),
    "FILTER_CARD_ARTIFACT": Filter(types={"artifact"}),
    "FILTER_CARD_ENCHANTMENT": Filter(types={"enchantment"}),
    "FILTER_CARD_INSTANT": Filter(types={"instant"}),
    "FILTER_CARD_SORCERY": Filter(types={"sorcery"}),
    "FILTER_CARD_PLANESWALKER": Filter(types={"planeswalker"}),
    "FILTER_PERMANENT_ARTIFACT_OR_ENCHANTMENT": Filter(anyof=[Filter(types={"artifact"}), Filter(types={"enchantment"})]),
    "FILTER_SPELL_A_CREATURE": Filter(types={"creature"}),
    "FILTER_SPELL_CREATURE": Filter(types={"creature"}),
    "FILTER_SPELL_NON_CREATURE": Filter(nontypes={"creature"}),
    "FILTER_SPELL_A_NON_CREATURE": Filter(nontypes={"creature"}),
    "FILTER_SPELL_INSTANT_OR_SORCERY": Filter(types={"instant", "sorcery"}),
    "FILTER_INSTANT_OR_SORCERY_SPELL": Filter(types={"instant", "sorcery"}),
    "FILTER_SPELL_AN_INSTANT_OR_SORCERY": Filter(types={"instant", "sorcery"}),
    "FILTER_SPELL_AN_ARTIFACT": Filter(types={"artifact"}),
    "FILTER_SPELL_AN_ENCHANTMENT": Filter(types={"enchantment"}),
    "FILTER_SPELL_A_PLANESWALKER": Filter(types={"planeswalker"}),
}
FILTER_CTORS = {          # class -> base filter
    "FilterCreaturePermanent": Filter(types={"creature"}), "FilterControlledCreaturePermanent": Filter(types={"creature"}, controller="you"),
    "FilterPermanent": Filter(types={"permanent"}), "FilterControlledPermanent": Filter(types={"permanent"}, controller="you"),
    "FilterArtifactPermanent": Filter(types={"artifact"}), "FilterControlledArtifactPermanent": Filter(types={"artifact"}, controller="you"),
    "FilterEnchantmentPermanent": Filter(types={"enchantment"}), "FilterControlledEnchantmentPermanent": Filter(types={"enchantment"}, controller="you"),
    "FilterLandPermanent": Filter(types={"land"}), "FilterControlledLandPermanent": Filter(types={"land"}, controller="you"),
    "FilterPlaneswalkerPermanent": Filter(types={"planeswalker"}), "FilterOpponentsCreaturePermanent": Filter(types={"creature"}, controller="opp"),
    "FilterNonlandPermanent": Filter(nontypes={"land"}), "FilterSpell": Filter(), "FilterCard": Filter(),
    "FilterCreatureCard": Filter(types={"creature"}), "FilterLandCard": Filter(types={"land"}),
    "FilterArtifactCard": Filter(types={"artifact"}), "FilterInstantOrSorceryCard": Filter(types={"instant", "sorcery"}),
}
_TYPE_WORDS = {"Artifact", "Creature", "Enchantment", "Land", "Planeswalker", "Instant", "Sorcery", "Battle"}
_MODS = {"Attacking": ("attacking", True), "Tapped": ("tapped", True), "Untapped": ("tapped", False),
         "Token": ("token", True), "Legendary": ("legendary", True), "Basic": ("basic", True),
         "Blocking": ("combatant", True)}


def _derive_filter(name: str):
    """FilterControlledCreaturePermanent, FilterCreatureOrPlaneswalkerPermanent, FilterAttackingCreature ... -> Filter."""
    if not name.startswith("Filter"):
        return None
    rest = name[6:]
    f = Filter()
    for pre, c in (("Controlled", "you"), ("Opponents", "opp")):
        if rest.startswith(pre):
            f.controller = c
            rest = rest[len(pre):]
    for _ in range(2):
        for suf in ("Permanent", "Card", "Spell"):
            if rest.endswith(suf):
                rest = rest[:-len(suf)]
                break
    changed = True
    while changed:
        changed = False
        if rest.startswith("AttackingOrBlocking"):
            f.combatant = True
            rest = rest[len("AttackingOrBlocking"):]
            changed = True
        for m, (attr, val) in _MODS.items():
            if rest.startswith(m):
                setattr(f, attr, val)
                rest = rest[len(m):]
                changed = True
        for m, attr in (("Nonland", "land"), ("Noncreature", "creature"), ("Nonartifact", "artifact")):
            if rest.startswith(m):
                f.nontypes.add(attr)
                rest = rest[len(m):]
                changed = True
    if rest:
        for part in re.split(r"Or|And", rest):
            if part not in _TYPE_WORDS:
                return None
            f.types.add(part.lower())
    elif not f.nontypes:
        f.types.add("permanent")
    return f


class _DynFilters(dict):
    def __contains__(self, k):
        return dict.__contains__(self, k) or _derive_filter(k) is not None

    def __getitem__(self, k):
        return dict.__getitem__(self, k) if dict.__contains__(self, k) else _derive_filter(k)


FILTER_CTORS = _DynFilters(FILTER_CTORS)
COLORS = {"WHITE": "W", "BLUE": "U", "BLACK": "B", "RED": "R", "GREEN": "G"}


def _copy(f: Filter) -> Filter:
    import copy
    return copy.deepcopy(f)


def filt(n: Node, env=None) -> Filter:
    env = env or {}
    if n.kind == "name":
        base = n.name.split(".")[-1]
        if n.name.startswith("StaticFilters."):
            if base in STATIC_FILTERS:
                return _copy(STATIC_FILTERS[base])
            bad(f"static filter {base}")
        if n.name in env:
            v = env[n.name]
            if isinstance(v, Filter):
                return v
            bad(f"filter variable {n.name}")
    if n.kind == "new" and n.name in FILTER_CTORS:
        f = _copy(FILTER_CTORS[n.name])
        chain_ok(n)
        return f
    bad(f"filter {n!r}")


def apply_predicate(f: Filter, p: Node):
    """filter.add(<predicate>) for the predicates we understand."""
    h = head(p)
    full = p.name if p.kind == "name" else ""
    if p.kind == "name" and p.chain and p.chain[0][0] == "getPredicate":
        if full.startswith("CardType."):
            f.types.discard("permanent")
            f.types.add(full.split(".")[1].lower())
            return
        if full.startswith("SubType."):
            f.subtypes.add(full.split(".")[1].lower().replace("_", " "))
            return
    if p.kind == "name" and p.chain and p.chain[0][0] == "getControllerPredicate" and full in CONTROLLER:
        c = CONTROLLER[full]
        if c in ("you", "opp"):
            f.controller = c
            return
    if p.kind == "name" and full.startswith("SuperType.") and p.chain and p.chain[0][0] == "getPredicate":
        if full == "SuperType.LEGENDARY":
            f.legendary = True
            return
        if full == "SuperType.BASIC":
            f.basic = True
            return
    if p.kind == "name" and full == "TokenPredicate.FALSE":
        f.token = False
        return
    if p.kind == "new" and p.name == "AbilityPredicate" and p.args:
        f.keywords.add(keyword_of(p.args[0]))
        return
    if p.kind == "call" and p.name == "Predicates.or" or (p.kind == "name" and full == "Predicates" and p.chain and p.chain[0][0] == "or"):
        parts = p.args if p.kind == "call" else p.chain[0][1]
        subs = []
        for q in parts:
            g = Filter(types={"permanent"})
            apply_predicate(g, q)
            subs.append(g)
        f.anyof.append(subs[0] if len(subs) == 1 else Filter(types={"permanent"}, anyof=subs))
        return
    if p.kind == "name" and full == "AnotherPredicate.instance":
        f.other = True
        return
    if p.kind == "name" and full == "TappedPredicate.TAPPED":
        f.tapped = True
        return
    if p.kind == "name" and full == "TappedPredicate.UNTAPPED":
        f.tapped = False
        return
    if p.kind == "name" and full == "TokenPredicate.TRUE":
        f.token = True
        return
    if p.kind == "name" and full == "AttackingPredicate.instance":
        f.attacking = True
        return
    if p.kind == "name" and full == "EnchantedPredicate.instance":
        bad("enchanted predicate")
    if p.kind == "new" and p.name == "ColorPredicate" and p.args and p.args[0].kind == "name":
        c = COLORS.get(p.args[0].name.split(".")[-1])
        if c:
            f.colors.add(c)
            return
    if p.kind == "new" and p.name == "SubtypePredicate" and p.args:
        f.subtypes.add(p.args[0].name.split(".")[-1].lower().replace("_", " "))
        return
    if p.kind == "new" and p.name == "ControllerPredicate" and p.args:
        c = CONTROLLER.get(p.args[0].name)
        if c in ("you", "opp"):
            f.controller = c
            return
    if h == "Predicates" or (p.kind == "call" and p.name == "Predicates.not"):
        pass
    if p.kind == "call" and p.name == "Predicates.not" or (p.kind == "name" and p.name == "Predicates" and p.chain and p.chain[0][0] == "not"):
        inner = p.args[0] if p.kind == "call" else p.chain[0][1][0]
        g = Filter()
        apply_predicate(g, inner)
        f.nontypes |= g.types - {"permanent"}
        f.nonsubtypes |= g.subtypes
        f.noncolors |= g.colors
        if g.tapped is not None:
            f.tapped = not g.tapped
        if g.token is not None:
            f.token = not g.token
        return
    if p.kind == "new" and p.name in ("PowerPredicate", "ManaValuePredicate") and len(p.args) == 2:
        cmp_, v = p.args[0].name, lit(p.args[1])
        attr = "power" if p.name == "PowerPredicate" else "cmc"
        if cmp_.endswith("FEWER_THAN"):
            setattr(f, attr + "_max", v - 1)
            return
        if cmp_.endswith("MORE_THAN"):
            setattr(f, attr + "_min", v + 1)
            return
        if cmp_.endswith("OR_LESS"):
            setattr(f, attr + "_max", v)
            return
        if cmp_.endswith("OR_GREATER"):
            setattr(f, attr + "_min", v)
            return
    bad(f"predicate {p!r}")


# ------------------------------------------------------------------ conditions -> cond tuples
def condition(n: Node, env):
    if n.kind == "name" and n.name in env and isinstance(env[n.name], Node):
        return condition(env[n.name], env)
    h = head(n)
    if n.kind == "name" and n.name == "MyTurnCondition" or h == "MyTurnCondition":
        return ("turn_you",)
    if h.startswith("KickedCondition"):
        return ("kicked",)
    if h in ("YouControlPermanentCondition",) and n.args:
        f = filt(n.args[0], env)
        f.controller = "you"
        return ("control", f)
    if h in ("ControlsPermanentCondition", "PermanentsOnTheBattlefieldCondition") and n.args:
        f = filt(n.args[0], env)
        f.controller = "you"
        return ("control", f)
    if h == "OpponentControlsPermanentCondition" and n.args:
        return ("opp_control", filt(n.args[0], env))
    if h == "LifeCompareCondition" and len(n.args) == 3 and head(n.args[0]) == "TargetController.YOU":
        v = lit(n.args[2])
        c = n.args[1].name
        if c.endswith("MORE_THAN"):
            return ("life_ge", v + 1)
        if c.endswith("OR_GREATER"):
            return ("life_ge", v)
        if c.endswith("FEWER_THAN"):
            return ("life_le", v - 1)
        if c.endswith("OR_LESS"):
            return ("life_le", v)
    if h == "SourceTappedCondition":
        return ("tapped",)
    if h == "SourceAttackingCondition":
        return ("attacking",)
    if h == "ThresholdCondition":
        return ("gy_ge", 7)
    if h == "CardsInControllerGraveyardCondition" and n.args:
        return ("gy_ge", lit(n.args[-1]) if len(n.args) == 1 else lit(n.args[1]))
    bad(f"condition {h}")


# ------------------------------------------------------------------ the ability under construction
class Build:
    def __init__(self, kind):
        self.kind = kind
        self.effects: list = []
        self.targets: list = []
        self.cost = None
        self.trigger = None
        self.optional = False
        self.static = None
        self.sorcery = False
        self.once = False
        self.zone = "battlefield"
        self.mana = []
        self.keyword = ""
        self.text = ""
        self.icnd = None
        self.chapters = None


def target_spec(n: Node, env) -> TargetSpec:
    h = head(n)
    if n.kind == "name" and n.name in env:
        return target_spec(env[n.name], env)
    if n.kind != "new":
        bad(f"target {n!r}")
    chain_ok(n, ("withNotTarget", "setNotTarget") if False else ())
    cnt = 1
    up_to = False
    a = n.args
    if h in ("TargetCreaturePermanent", "TargetPermanent", "TargetControlledCreaturePermanent", "TargetControlledPermanent",
             "TargetArtifactPermanent", "TargetEnchantmentPermanent", "TargetLandPermanent", "TargetOpponentsCreaturePermanent",
             "TargetCreatureOrPlaneswalker", "TargetAnyTarget", "TargetPlayer", "TargetOpponent", "TargetNonlandPermanent",
             "TargetPlaneswalkerPermanent"):
        f = None
        nums = [x for x in a if x.kind == "lit" and isinstance(x.value, int)]
        rest = [x for x in a if not (x.kind == "lit" and isinstance(x.value, int))]
        if len(nums) == 1:
            cnt = nums[0].value
        elif len(nums) == 2:
            cnt, up_to = nums[1].value, nums[0].value == 0
            if nums[0].value not in (0, nums[1].value):
                bad("target range")
        for r in rest:
            if r.kind == "lit" and isinstance(r.value, bool):
                continue
            f = filt(r, env)
        base = {"TargetCreaturePermanent": Filter(types={"creature"}),
                "TargetControlledCreaturePermanent": Filter(types={"creature"}, controller="you"),
                "TargetOpponentsCreaturePermanent": Filter(types={"creature"}, controller="opp"),
                "TargetPermanent": Filter(types={"permanent"}), "TargetControlledPermanent": Filter(types={"permanent"}, controller="you"),
                "TargetArtifactPermanent": Filter(types={"artifact"}), "TargetEnchantmentPermanent": Filter(types={"enchantment"}),
                "TargetLandPermanent": Filter(types={"land"}), "TargetNonlandPermanent": Filter(nontypes={"land"}),
                "TargetPlaneswalkerPermanent": Filter(types={"planeswalker"}),
                "TargetCreatureOrPlaneswalker": Filter(types={"creature", "planeswalker"})}.get(h)
        if h in ("TargetPlayer", "TargetOpponent"):
            return TargetSpec(kind="player", players="opp" if h == "TargetOpponent" else "any", count=cnt, up_to=up_to,
                              desc="target " + ("opponent" if h == "TargetOpponent" else "player"))
        if h == "TargetAnyTarget":
            return TargetSpec(kind="any", count=cnt, up_to=up_to, desc="any target")
        ff = f if f is not None else base
        if f is not None and base is not None and h != "TargetPermanent":
            ff = _copy(f)
            ff.types = ff.types or set(base.types)
            if base.controller != "any":
                ff.controller = base.controller
        return TargetSpec(kind="obj", filt=ff, count=cnt, up_to=up_to, desc="target " + "/".join(sorted(ff.types or {"permanent"})))
    if h in ("TargetCardInYourGraveyard", "TargetCreatureCard") or h == "TargetCardInGraveyard":
        f = Filter()
        for x in a:
            if not (x.kind == "lit" and isinstance(x.value, int)):
                f = filt(x, env)
        if not f.types:
            f.types = {"permanent"} if False else set()
        return TargetSpec(kind="gycard", filt=f, players="you" if "Your" in h else "any", zone="graveyard",
                          desc="target card in a graveyard")
    if h == "TargetSpell":
        f = Filter()
        for x in a:
            if not (x.kind == "lit" and isinstance(x.value, int)):
                f = filt(x, env)
        return TargetSpec(kind="spell", filt=f, zone="stack", desc="target spell")
    bad(f"target class {h}")


# ------------------------------------------------------------------ tokens
def token_effect(tok: Node, amt, tapped=False, attacking=False):
    if tok.kind != "new":
        bad("token expr")
    chain_ok(tok)
    name = tok.name
    nm = {"TreasureToken": "treasure token", "ClueArtifactToken": "clue token", "FoodToken": "food token",
          "BloodToken": "blood token", "ClueToken": "clue token"}.get(name)
    desc = nm
    if desc is None:
        f = next(XMAGE_ROOT.glob(f"Mage/src/main/java/mage/game/permanent/token/{name}.java"), None)
        if f is None:
            bad(f"token class {name}")
        m = re.search(r'super\(\s*"[^"]*"\s*,\s*"([^"]+)"', f.read_text(encoding="utf-8", errors="ignore"))
        if not m or tok.args:
            bad("token description")
        desc = m.group(1).lower()
    e = parse_token(desc, amt)
    if e is None:
        bad(f"token '{desc}'")
    if attacking:
        e.a["enters"] = "attacking"
    if tapped:
        e.a["tapped"] = True
    return e


# ------------------------------------------------------------------ effects
COUNTER_NAMES = {"P1P1": "+1/+1", "M1M1": "-1/-1", "P1P0": "+1/+0", "P0P1": "+0/+1", "P2P2": "+2/+2",
                 "M2M2": "-2/-2", "M1M0": "-1/-0", "M0M1": "-0/-1", "M0M2": "-0/-2", "P1P2": "+1/+2"}


def counter_kind(n: Node):
    if n.kind == "name" and n.name.startswith("CounterType.") and n.chain and n.chain[0][0] == "createInstance":
        a = n.chain[0][1]
        key = n.name.split(".", 1)[1]
        kind = COUNTER_NAMES.get(key, key.lower().replace("_", " "))
        return kind, (lit(a[0]) if a else 1)
    bad("counter type")


def keyword_of(n: Node):
    if n.kind == "name" and n.name.endswith(".class") and n.name[:-6] in KEYWORD_CLASSES:
        return KEYWORD_CLASSES[n.name[:-6]]
    if n.kind == "name" and n.name in KEYWORD_CLASSES and all(m == "getInstance" for m, _ in n.chain):
        return KEYWORD_CLASSES[n.name]
    if n.kind == "new" and n.name in KEYWORD_CLASSES and all(x.kind == "lit" and x.value is False for x in n.args):
        return KEYWORD_CLASSES[n.name]
    bad(f"ability {n!r}")


class Ctx:
    def __init__(self, env, in_static=False):
        self.env = env
        self.in_static = in_static
        self.aura = False


def duration_kind(n: Node | None, default="eot"):
    if n is None:
        return default
    if n.name in DURATION_EOT:
        return "eot"
    if n.name in DURATION_STATIC:
        return "static"
    bad(f"duration {n.name}")


def effects_of(n: Node, cx: Ctx):
    """XMage effect expression -> (list[Effect] | Static)."""
    if n.kind == "name" and n.name in cx.env and isinstance(cx.env[n.name], Node):
        return effects_of(cx.env[n.name], cx)
    h = head(n)
    a = n.args
    chain_ok(n)
    P = lambda x: amount(x)
    if h == "DrawCardSourceControllerEffect":
        v, per = P(a[0])
        return [Effect("draw", {"n": v, "per": per, "who": "you"})]
    if h == "GainLifeEffect":
        v, per = P(a[0])
        return [Effect("gain_life", {"n": v, "per": per, "who": "you"})]
    if h == "LoseLifeSourceControllerEffect":
        v, per = P(a[0])
        return [Effect("lose_life", {"n": v, "who": "you"})]
    if h == "LoseLifeTargetEffect":
        v, per = P(a[0])
        return [Effect("lose_life", {"n": v, "tgt": 0})]
    if h == "DamageTargetEffect":
        v, per = P(a[0])
        return [Effect("damage", {"amount": v, "per": per, "tgt": 0})]
    if h == "DamagePlayersEffect":
        v, per = P(a[0])
        who = "each"
        if len(a) > 1 and a[1].kind == "name":
            who = {"you": "you", "opp": "each_opp", "each": "each"}[CONTROLLER[a[1].name]]
        return [Effect("damage", {"amount": v, "per": per, "who": who})]
    if h == "DamageAllEffect":
        v, per = P(a[0])
        return [Effect("damage", {"amount": v, "per": per, "group": filt(a[1], cx.env)})]
    if h in ("AddCountersSourceEffect", "AddCountersTargetEffect"):
        k, n0 = counter_kind(a[0])
        v = n0
        per = None
        if len(a) > 1 and a[1].kind != "name" or (len(a) > 1 and a[1].kind == "name" and not a[1].name.startswith("Outcome")):
            v, per = P(a[1])
            v = v * n0 if isinstance(v, int) else v
        e = Effect("addcounter", {"n": v, "per": per, "kind": k})
        if h == "AddCountersSourceEffect":
            e.a["self"] = True
        else:
            e.a["tgt"] = 0
        return [e]
    if h == "BoostTargetEffect":
        p, t = lit(a[0]), lit(a[1])
        if duration_kind(a[2] if len(a) > 2 else None) != "eot":
            bad("boost duration")
        return [Effect("pump", {"dp": p, "dt": t, "kws": (), "tgt": 0})]
    if h == "BoostSourceEffect":
        p, t = lit(a[0]), lit(a[1])
        if duration_kind(a[2]) == "eot":
            return [Effect("pump", {"dp": p, "dt": t, "kws": (), "self": True})]
        return Static("buff", None, p, t, (), scope="self")
    if h in ("BoostControlledEffect", "BoostAllEffect"):
        p, t = lit(a[0]), lit(a[1])
        dk = duration_kind(a[2])
        f = Filter(types={"creature"}, controller="you" if h == "BoostControlledEffect" else "any")
        exclude = False
        for x in a[3:]:
            if x.kind == "lit" and isinstance(x.value, bool):
                exclude = x.value
            else:
                f = filt(x, cx.env)
                if h == "BoostControlledEffect":
                    f.controller = "you"
        f.other = exclude
        if dk == "eot":
            return [Effect("pump", {"dp": p, "dt": t, "kws": (), "group": f})]
        return Static("buff", f, p, t, ())
    if h in ("BoostEnchantedEffect", "BoostEquippedEffect"):
        return Static("buff", None, lit(a[0]), lit(a[1]), (), scope="enchanted" if "Enchanted" in h else "equipped")
    if h == "DestroyTargetEffect":
        if a and not (a[0].kind == "lit"):
            bad("destroy args")
        return [Effect("destroy", {"tgt": 0})]
    if h == "DestroyAllEffect":
        return [Effect("destroy", {"group": filt(a[0], cx.env)})]
    if h == "ExileTargetEffect" and not any(x.kind != "lit" for x in a):
        return [Effect("exile", {"tgt": 0})]
    if h == "ExileUntilSourceLeavesEffect":
        return [Effect("exile", {"tgt": 0, "until_leaves": True})]
    if h == "ReturnToHandTargetEffect":
        return [Effect("bounce", {"tgt": 0})]
    if h == "TapTargetEffect":
        return [Effect("tap", {"tgt": 0})]
    if h == "UntapTargetEffect":
        return [Effect("untap", {"tgt": 0})]
    if h == "ScryEffect":
        return [Effect("scry", {"n": lit(a[0])})]
    if h == "SurveilEffect":
        return [Effect("surveil", {"n": lit(a[0])})]
    if h == "MillCardsControllerEffect":
        return [Effect("mill", {"n": lit(a[0]), "who": "you"})]
    if h == "DiscardControllerEffect":
        return [Effect("discard", {"n": lit(a[0]), "random": len(a) > 1 and lit(a[1]), "who": "you"})]
    if h == "DiscardTargetEffect":
        return [Effect("discard", {"n": lit(a[0]), "random": len(a) > 1 and lit(a[1]), "tgt": 0})]
    if h == "CreateTokenEffect":
        amt = 1
        if len(a) > 1:
            amt, per = P(a[1])
            if per is not None:
                bad("token per")
        tapped = len(a) > 2 and lit(a[2])
        att = len(a) > 3 and lit(a[3])
        return [token_effect(a[0], amt, tapped, att)]
    if h == "DrawDiscardControllerEffect":
        nd, nx = (lit(a[0]), lit(a[1])) if len(a) >= 2 and a[0].kind == "lit" and isinstance(a[0].value, int) else (1, 1)
        opt = bool(a and a[-1].kind == "lit" and a[-1].value is True)
        return [Effect("draw", {"n": nd, "per": None, "who": "you"}, optional=opt),
                Effect("discard", {"n": nx, "random": False, "who": "you"})]
    if h == "DamageControllerEffect":
        v, per = P(a[0])
        return [Effect("damage", {"amount": v, "per": per, "who": "you"})]
    if h == "MillCardsTargetEffect":
        return [Effect("mill", {"n": lit(a[0]), "tgt": 0})]
    if h == "GainAbilityAllEffect":
        k = keyword_of(a[0])
        f = filt(a[2], cx.env)
        if duration_kind(a[1]) == "eot":
            return [Effect("pump", {"dp": 0, "dt": 0, "kws": (k,), "group": f})]
        return Static("buff", f, 0, 0, (k,))
    if h == "CounterTargetEffect" and not a:
        return [Effect("counter", {"tgt": 0})]
    if h in ("ReturnFromGraveyardToHandTargetEffect", "ReturnFromGraveyardToBattlefieldTargetEffect") and (
            not a or all(x.kind == "lit" for x in a)):
        return [Effect("return_gy", {"tgt": 0, "dest": "hand" if "Hand" in h else "battlefield"})]
    if h in ("SearchLibraryPutInHandEffect", "SearchLibraryPutInPlayEffect") and a and a[0].kind == "new" \
            and a[0].name == "TargetCardInLibrary":
        f, n_, up = Filter(), 1, False
        nums = [x for x in a[0].args if x.kind == "lit" and isinstance(x.value, int)]
        for x in a[0].args:
            if not (x.kind == "lit" and isinstance(x.value, int)):
                f = filt(x, cx.env)
        if len(nums) == 1:
            n_ = nums[0].value
        elif len(nums) == 2:
            n_, up = nums[1].value, nums[0].value == 0
        tapped = h.endswith("PlayEffect") and len(a) > 1 and a[1].kind == "lit" and a[1].value is True
        return [Effect("search", {"n": n_, "upto": up, "filt": f, "dest": "hand" if "Hand" in h else "battlefield",
                                  "tapped": tapped})]
    if h == "LookLibraryAndPickControllerEffect" and len(a) >= 4:
        nums = [x for x in a if x.kind == "lit" and isinstance(x.value, int)]
        puts = [x.name for x in a if x.kind == "name" and x.name.startswith("PutCards.")]
        flt = [x for x in a if x.kind in ("new", "name") and not (x.kind == "name" and x.name.startswith("PutCards."))]
        if len(nums) != 2 or len(puts) != 2:
            bad("look shape")
        dest = {"PutCards.HAND": "hand", "PutCards.BATTLEFIELD": "battlefield",
                "PutCards.BATTLEFIELD_TAPPED": "battlefield"}.get(puts[0])
        rest = {"PutCards.BOTTOM_RANDOM": "bottom", "PutCards.BOTTOM_ANY": "bottom", "PutCards.GRAVEYARD": "graveyard"}.get(puts[1])
        if dest is None or rest is None:
            bad("look destinations")
        return [Effect("look", {"n": nums[0].value, "filt": filt(flt[0], cx.env) if flt else None, "dest": dest,
                                "take": nums[1].value, "rest": rest, "tapped": puts[0].endswith("TAPPED")})]
    if h == "AttachEffect":
        cx.aura = True
        return []
    if h == "BecomesMonarchSourceEffect":
        return [Effect("monarch", {})]
    if h == "ProliferateEffect":
        return [Effect("proliferate", {})]
    if h == "RegenerateSourceEffect":
        return [Effect("regenerate", {"self": True})]
    if h == "GainAbilitySourceEffect":
        k = keyword_of(a[0])
        if duration_kind(a[1] if len(a) > 1 else None, "static") == "eot":
            return [Effect("pump", {"dp": 0, "dt": 0, "kws": (k,), "self": True})]
        return Static("buff", None, 0, 0, (k,), scope="self")
    if h == "GainAbilityTargetEffect":
        if duration_kind(a[1] if len(a) > 1 else None) != "eot":
            bad("gain duration")
        return [Effect("pump", {"dp": 0, "dt": 0, "kws": (keyword_of(a[0]),), "tgt": 0})]
    if h == "GainAbilityControlledEffect":
        k = keyword_of(a[0])
        f = filt(a[2], cx.env)
        f.controller = "you"
        f.other = len(a) > 3 and lit(a[3])
        if duration_kind(a[1]) == "eot":
            return [Effect("pump", {"dp": 0, "dt": 0, "kws": (k,), "group": f})]
        return Static("buff", f, 0, 0, (k,))
    if h == "GainAbilityAttachedEffect":
        sc = "enchanted" if "AURA" in a[1].name else "equipped" if "EQUIPMENT" in a[1].name else None
        if sc is None:
            bad("attachment type")
        return Static("buff", None, 0, 0, (keyword_of(a[0]),), scope=sc)
    if h == "ConditionalOneShotEffect":
        if len(a) == 4 or len(a) < 2:
            bad("otherwise effect")
        inner = effects_of(a[0], cx)
        cnd = condition(a[1], cx.env)
        for e in inner:
            if cnd == ("kicked",):
                e.cond = "kicked"
            else:
                e.cnd = cnd
        return inner
    if h == "ConditionalContinuousEffect":
        inner = effects_of(a[0], cx)
        if not isinstance(inner, Static) or len(a) != 3:
            bad("conditional continuous")
        inner.cnd = condition(a[1], cx.env)
        return inner
    if h == "DoIfCostPaid":
        eff = effects_of(a[0], cx)
        cost = a[1] if len(a) == 2 else bad("DoIfCostPaid shape")
        c = cost_of_node(cost, cx)
        head_e = Effect("pay", {"cost": c.mana}, optional=True) if not (c.sac_filter or c.discard or c.life) else None
        if head_e is None:
            if c.sac_filter:
                head_e = Effect("paycost", {"kind": "sacrifice", "filt": c.sac_filter}, optional=True)
            elif c.discard:
                head_e = Effect("paycost", {"kind": "discard"}, optional=True)
            else:
                head_e = Effect("paycost", {"kind": "life", "n": c.life}, optional=True)
        for e in eff:
            e.if_you_do = True
        return [head_e] + eff
    bad(f"effect {h}")


# ------------------------------------------------------------------ costs
def cost_of_node(n: Node, cx: Ctx, c: ActCost | None = None) -> ActCost:
    c = c or ActCost()
    h = head(n)
    chain_ok(n)
    if h == "TapSourceCost":
        c.tap = True
    elif h == "SacrificeSourceCost":
        c.sac_self = True
    elif h == "GenericManaCost":
        c.mana = c.mana.plus(ManaCost(generic=lit(n.args[0])))
    elif h in ("ManaCostsImpl", "ManaCostImpl"):
        c.mana = c.mana.plus(ManaCost.parse(lit(n.args[0]) if n.args else ""))
    elif h == "PayLifeCost":
        c.life += lit(n.args[0])
    elif h == "DiscardCardCost" and not n.args:
        c.discard += 1
    elif h == "SacrificeTargetCost" and n.args:
        a0 = n.args[0]
        if a0.kind == "new" and a0.name.startswith("Target"):
            f = target_spec(a0, cx.env).filt
        else:
            f = filt(a0, cx.env) if a0.kind != "new" or a0.name in FILTER_CTORS else None
        if f is None:
            bad("sac target")
        c.sac_filter = f
    elif h == "ExileSourceCost":
        c.exile_self = True
    else:
        bad(f"cost {h}")
    return c


# ------------------------------------------------------------------ whole cards
MANA_CLASSES = {"ColorlessManaAbility": ["C"], "WhiteManaAbility": ["W"], "BlueManaAbility": ["U"],
                "BlackManaAbility": ["B"], "RedManaAbility": ["R"], "GreenManaAbility": ["G"],
                "AnyColorManaAbility": ["W", "U", "B", "R", "G"]}
TRIGGER_CLASSES = {
    "EntersBattlefieldTriggeredAbility": lambda a: Trigger("etb", "self"),
    "DiesSourceTriggeredAbility": lambda a: Trigger("dies", "self"),
    "AttacksTriggeredAbility": lambda a: Trigger("attacks", "self"),
    "DealsCombatDamageToAPlayerTriggeredAbility": lambda a: Trigger("combat_damage_player", "self"),
    "BlocksTriggeredAbility": lambda a: Trigger("blocks", "self"),
    "BeginningOfUpkeepTriggeredAbility": lambda a: _phase("upkeep", a),
    "BeginningOfEndStepTriggeredAbility": lambda a: _phase("end_step", a),
    "BeginningOfCombatTriggeredAbility": lambda a: _phase("begin_combat", a),
    "BeginningOfDrawTriggeredAbility": lambda a: _phase("draw_step", a),
}


def _phase(ev, a):
    owner = "you"
    for x in a:
        if x.kind == "name" and x.name in CONTROLLER:
            owner = CONTROLLER[x.name]
    return Trigger(ev, "self", step_owner=owner)


def split_trigger_args(n: Node):
    """-> (effect node, optional, other args) for the common (…, Effect, boolean optional) shapes."""
    eff = next((x for x in n.args if x.kind == "new" and x.name.endswith("Effect") or x.name == "DoIfCostPaid"
                or x.name.startswith("Conditional")), None) if False else None
    for x in n.args:
        if x.kind == "new" and (x.name.endswith("Effect") or x.name in ("DoIfCostPaid",)):
            eff = x
            break
    if eff is None:
        bad("trigger effect")
    optional = any(x.kind == "lit" and x.value is True for x in n.args)
    return eff, optional


def build_ability(n: Node, cx: Ctx) -> Build:
    h = head(n)
    cond = None
    for m, a in n.chain:
        if m == "withInterveningIf" and a:
            cond = condition(a[0], cx.env)
    n.chain = [(m, a) for m, a in n.chain if m not in ("withInterveningIf", "getInstance")]
    chain_ok(n)
    b = _build_ability(n, cx, h)
    if cond is not None:
        b.icnd = cond
    return b


def _build_ability(n: Node, cx: Ctx, h: str) -> Build:
    if h in TRIGGER_CLASSES:
        b = Build("triggered")
        eff, b.optional = split_trigger_args(n)
        b.trigger = TRIGGER_CLASSES[h](n.args)
        r = effects_of(eff, cx)
        if isinstance(r, Static):
            bad("static effect inside trigger")
        b.effects = r
        return b
    if h == "SpellCastControllerTriggeredAbility":
        b = Build("triggered")
        eff, b.optional = split_trigger_args(n)
        f = None
        for x in n.args:
            if x is not eff and x.kind == "name" and x.name.startswith("StaticFilters"):
                f = filt(x, cx.env)
            elif x is not eff and x.kind == "name" and x.name in cx.env:
                f = cx.env[x.name]
        b.trigger = Trigger("cast", "you", f if f and (f.types or f.nontypes or f.colors) else None)
        b.effects = effects_of(eff, cx)
        return b
    if h == "SimpleActivatedAbility":
        b = Build("activated")
        args = [x for x in n.args if not (x.kind == "name" and x.name.startswith("Zone."))]
        if len(args) != 2:
            bad("activated shape")
        r = effects_of(args[0], cx)
        if isinstance(r, Static):
            bad("static effect in activation")
        b.effects = r
        b.cost = cost_of_node(args[1], cx)
        return b
    if h in ("ActivateAsSorceryActivatedAbility",):
        b = Build("activated")
        args = [x for x in n.args if not (x.kind == "name" and x.name.startswith("Zone."))]
        r = effects_of(args[0], cx)
        if isinstance(r, Static):
            bad("static effect in activation")
        b.effects, b.sorcery = r, True
        b.cost = cost_of_node(args[1], cx)
        return b
    if h == "SimpleStaticAbility":
        b = Build("static")
        eff = [x for x in n.args if not (x.kind == "name" and x.name.startswith("Zone."))]
        if len(eff) != 1:
            bad("static shape")
        r = effects_of(eff[0], Ctx(cx.env, True))
        if not isinstance(r, Static):
            bad("static ability with a one-shot effect")
        b.static = r
        return b
    if h in MANA_CLASSES:
        b = Build("mana")
        b.cost = ActCost(tap=True)
        b.mana = MANA_CLASSES[h]
        return b
    if h == "SimpleManaAbility":
        a0 = [x for x in n.args if not (x.kind == "name" and x.name.startswith("Zone."))]
        costs = [x for x in a0 if head(x) in ("TapSourceCost",)]
        mana = [x for x in a0 if x.kind == "name" and x.name == "Mana" and x.chain]
        if len(costs) != 1 or len(mana) != 1 or len(a0) != 2:
            bad("simple mana shape")
        m, a = mana[0].chain[0]
        sym = {"RedMana": "R", "GreenMana": "G", "BlueMana": "U", "WhiteMana": "W", "BlackMana": "B",
               "ColorlessMana": "C"}.get(m)
        if not sym or lit(a[0]) != 1:
            bad("simple mana amount")
        b = Build("mana")
        b.cost = ActCost(tap=True)
        b.mana = [sym]
        return b
    if h == "LoyaltyAbility" and len(n.args) == 2 and n.args[1].kind == "lit" and isinstance(n.args[1].value, int):
        b = Build("activated")
        r = effects_of(n.args[0], cx)
        if isinstance(r, Static):
            bad("static effect in loyalty ability")
        b.effects = r
        b.cost = ActCost(loyalty=n.args[1].value)
        b.sorcery = True
        return b
    if h == "SagaAbility":
        b = Build("saga")
        b.chapters = {}
        return b
    if h == "EntersBattlefieldTappedAbility":
        b = Build("static")
        b.static = Static("etb_tapped")
        return b
    if h == "KickerAbility" and n.args and n.args[0].kind == "lit" and isinstance(n.args[0].value, str):
        b = Build("kicker")
        b.cost = ActCost(mana=ManaCost.parse(n.args[0].value))
        return b
    if h == "EntersBattlefieldWithCountersAbility" and len(n.args) == 1:
        k, v = counter_kind(n.args[0])
        b = Build("static")
        b.static = Static("etb_counters", n=v, cond=k)
        return b
    if h == "EntersBattlefieldAbility" and n.args:
        e0 = n.args[0]
        if head(e0) == "EntersBattlefieldTappedEffect":
            b = Build("static")
            b.static = Static("etb_tapped")
            return b
        if head(e0) == "EntersBattlefieldWithXCountersEffect":
            k, _v = counter_kind(e0.args[0])
            b = Build("static")
            b.static = Static("etb_counters", n="X", cond=k)
            return b
        if head(e0) == "AddCountersSourceEffect" and len(e0.args) == 1:
            k, v = counter_kind(e0.args[0])
            b = Build("static")
            b.static = Static("etb_counters", n=v, cond=k)
            return b
        bad(f"ETB replacement {head(e0)}")
    if h == "DevoidAbility":
        b = Build("keyword")
        b.keyword = "devoid"
        return b
    if h == "CyclingAbility" and len(n.args) == 1:
        b = Build("cycling")
        b.cost = cost_of_node(n.args[0], cx)
        return b
    if h in ("ActivateIfConditionActivatedAbility", "LimitedTimesPerTurnActivatedAbility"):
        args = [x for x in n.args if not (x.kind == "name" and x.name.startswith("Zone."))]
        b = Build("activated")
        r = effects_of(args[0], cx)
        if isinstance(r, Static):
            bad("static effect in activation")
        b.effects, b.cost = r, cost_of_node(args[1], cx)
        if h == "ActivateIfConditionActivatedAbility":
            if len(args) != 3:
                bad("activation condition shape")
            b.icnd = condition(args[2], cx.env)
        else:
            if len(args) > 2:
                if not (args[2].kind == "lit" and args[2].value == 1) or len(args) > 3:
                    bad("activation limit")
            b.once = True
        return b
    if h in ("EntersBattlefieldControlledTriggeredAbility", "EntersBattlefieldAllTriggeredAbility", "LandfallAbility",
             "DiesCreatureTriggeredAbility"):
        b = Build("triggered")
        eff, b.optional = split_trigger_args(n)
        f = None
        for x in n.args:
            if x is not eff and not (x.kind == "lit") and not (x.kind == "name" and x.name.startswith("Zone.")):
                f = filt(x, cx.env)
        if h == "LandfallAbility":
            f = Filter(types={"land"}, controller="you")
        elif h == "EntersBattlefieldControlledTriggeredAbility":
            f = f or Filter(types={"permanent"})
            f.controller = "you"
        elif h == "DiesCreatureTriggeredAbility":
            f = f or Filter(types={"creature"})
            if any(x.kind == "lit" and x.value is True for x in n.args[2:3]):
                f.other = True
        else:
            f = f or Filter(types={"permanent"})
        b.trigger = Trigger("dies" if h == "DiesCreatureTriggeredAbility" else "etb", "any", f)
        r = effects_of(eff, cx)
        if isinstance(r, Static):
            bad("static effect inside trigger")
        b.effects = r
        return b
    if h in KEYWORD_CLASSES or (n.kind == "name" and head(n) in KEYWORD_CLASSES):
        b = Build("keyword")
        b.keyword = keyword_of(n)
        return b
    if h == "EnchantAbility":
        b = Build("keyword")
        b.keyword = "enchant"
        b.static = target_spec(n.args[0], cx.env)
        return b
    if h == "EquipAbility":
        b = Build("equip")
        c = [x for x in n.args if head(x) in ("GenericManaCost", "ManaCostsImpl")]
        if len(c) != 1:
            bad("equip cost")
        b.cost = cost_of_node(c[0], cx)
        return b
    if h == "WardAbility":
        b = Build("keyword")
        b.keyword = "ward"
        c = cost_of_node(n.args[0], cx)
        b.static = Static("ward", n=c.mana.cmc)
        return b
    bad(f"ability {h}")


ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}


def add_chapter(b: Build, args, cx):
    chs = [x for x in args if x.kind == "name" and x.name.startswith("SagaChapter.CHAPTER_")]
    if not chs or len(chs) > 2:
        bad("chapter range")
    lo = ROMAN[chs[0].name.rsplit("_", 1)[1]]
    hi = ROMAN[chs[-1].name.rsplit("_", 1)[1]]
    rest = [x for x in args if x is not args[0] and x not in chs]
    effs = [x for x in rest if not (x.kind == "new" and x.name.startswith("Target"))]
    tgts = [x for x in rest if x.kind == "new" and x.name.startswith("Target")]
    if len(effs) != 1:
        bad("chapter effects")
    r = effects_of(effs[0], cx)
    if isinstance(r, Static):
        bad("static chapter")
    specs = [target_spec(t, cx.env) for t in tgts]
    for c in range(lo, hi + 1):
        b.chapters[c] = (r, specs)


def finish(b: Build, text: str) -> Ability:
    if b.kind == "keyword":
        if b.keyword == "enchant":
            return Ability("keyword", text="enchant", keyword="enchant", aura=b.static.filt)
        if b.keyword == "ward":
            return Ability("keyword", text=text, keyword="ward", static=b.static)
        return Ability("keyword", text=b.keyword, keyword=b.keyword)
    if b.kind == "equip":
        a = Ability("activated", text=text, cost=b.cost, sorcery=True, equip=True)
        a.targets = [TargetSpec(filt=Filter(types={"creature"}, controller="you"), desc="creature you control")]
        a.effects = [Effect("attach", {"tgt": 0})]
        return a
    if b.kind == "saga":
        raise Unsupported("saga is expanded by the caller")
    if b.kind == "mana":
        return Ability("mana", text=text, cost=b.cost, mana=b.mana)
    if b.kind == "cycling":
        return Ability("activated", text=text, cost=b.cost, zone="hand", effects=[Effect("cycle", {})])
    if b.kind == "kicker":
        return Ability("keyword", text=text, keyword="kicker", cost=b.cost)
    if b.kind == "static":
        return Ability("static", text=text, static=b.static)
    if b.kind == "triggered":
        a = Ability("triggered", text=text, trigger=b.trigger, effects=b.effects, targets=b.targets,
                    optional=b.optional, complete=bool(b.effects))
        a.icnd = b.icnd
        return a
    if b.kind == "activated":
        a = Ability("activated", text=text, cost=b.cost, effects=b.effects, targets=b.targets,
                    sorcery=b.sorcery, complete=bool(b.effects))
        a.once_turn = b.once
        a.icnd = b.icnd
        return a
    bad("finish")


def translate_card(cs, d) -> list:
    """-> list[Ability] mirroring what the English parser would build, or raises Unsupported."""
    if cs is None or cs.base != "CardImpl":
        bad("not a plain card")
    if cs.unsupported:
        bad("unreadable statements")
    env = {}
    for k, v in cs.fields.items():
        try:
            env[k] = filt(v, env) if v.kind == "new" and v.name in FILTER_CTORS else v
        except Unsupported:
            env[k] = v
    for s in cs.static_stmts:
        if s[0] == "expr" and s[1].kind == "name" and s[1].chain and s[1].chain[0][0] == "add":
            f = env.get(s[1].name)
            if isinstance(f, Filter):
                apply_predicate(f, s[1].chain[0][1][0])
                continue
        bad("static block statement")
    cx = Ctx(env)
    abilities: list = []
    cur: dict = {}                       # variable -> Build
    spell = Build("spell")
    for s in cs.stmts:
        kind = s[0]
        ENV_NODES.env = env
        if kind == "assign":
            if s[1].startswith("this."):
                continue
        if kind in ("decl", "assign"):
            nm, expr = s[1], s[2]
            if expr.kind == "new" and (expr.name.endswith("Effect") or expr.name in ("DoIfCostPaid",)):
                env[nm] = expr
            elif expr.kind == "new" and expr.name in FILTER_CTORS:
                env[nm] = filt(expr, env)
            elif expr.kind == "new" and (expr.name.startswith("Target") or expr.name.endswith("Condition")):
                env[nm] = expr
            else:
                cur[nm] = (build_ability(expr, cx), s[3])
            continue
        if kind != "expr":
            bad("statement")
        e, comment = s[1], s[2]
        if e.kind == "name" and e.chain:
            base, (meth, args) = e.name, e.chain[0]
            if base == "this" and e.chain and e.chain[0][0] in ("setStartingLoyalty",):
                continue
            if base in ("this.subtype", "this.supertype", "this.color", "this.cardType") or base.startswith("this.subtype") \
                    or base.startswith("this.supertype") or base.startswith("this.color") or base.startswith("this.cardType"):
                continue
            if base in env and isinstance(env[base], Filter) and meth == "add":
                apply_predicate(env[base], args[0])
                continue
            if base in cur:
                b, txt = cur[base]
                if meth == "addEffect":
                    r = effects_of(args[0], cx)
                    if isinstance(r, Static):
                        bad("static effect added to trigger")
                    b.effects += r
                elif meth == "addTarget":
                    b.targets.append(target_spec(args[0], cx.env))
                elif meth == "addCost":
                    b.cost = cost_of_node(args[0], cx, b.cost or ActCost())
                elif meth in ("withFlavorWord", "setAbilityWord", "addHint", "setRuleVisible"):
                    pass
                elif meth == "addChapterEffect" and b.kind == "saga":
                    add_chapter(b, args, cx)
                else:
                    bad(f"ability method {meth}")
                continue
            if base == "this" and False:
                pass
            if base in ("this.getSpellAbility",):
                pass
        if e.kind == "call" and e.name in ("this.addAbility",):
            pass
        h = e.name if e.kind in ("name", "call") else ""
        # this.addAbility(X) / this.getSpellAbility().addEffect(X) arrive as name "this" with chain
        if e.kind == "name" and e.name == "this" and e.chain:
            meth, args = e.chain[0]
            if meth == "addAbility":
                x = args[0]
                if x.kind == "name" and x.name in cur:
                    b, txt = cur.pop(x.name)
                    if b.kind == "saga":
                        if not b.chapters:
                            bad("saga without chapters")
                        abilities.append(Ability("static", text="saga", static=Static("saga", n=max(b.chapters))))
                        for c, (effs, specs) in sorted(b.chapters.items()):
                            abilities.append(Ability("triggered", text=f"Chapter {c}", trigger=Trigger("chapter", "self", nth=c),
                                                     effects=effs, targets=list(specs), complete=bool(effs)))
                        continue
                    abilities.append(finish(b, comment or txt))
                else:
                    abilities.append(finish(build_ability(x, cx), comment))
                continue
            if meth == "getSpellAbility" and len(e.chain) == 2:
                m2, a2 = e.chain[1]
                if m2 == "addEffect":
                    r = effects_of(a2[0], cx)
                    if isinstance(r, Static):
                        bad("static in spell")
                    spell.effects += r
                elif m2 == "addTarget":
                    spell.targets.append(target_spec(a2[0], cx.env))
                elif m2 == "addCost":
                    spell.cost = cost_of_node(a2[0], cx, spell.cost or ActCost())
                else:
                    bad(f"spell method {m2}")
                continue
            if meth in ("addAbility",):
                pass
        bad(f"statement {e!r}")
    for nm, (b, txt) in cur.items():
        bad("ability variable never added")
    if cx.aura:
        spell.targets = []
    if spell.effects or spell.targets:
        sa = Ability("spell", text="", effects=spell.effects, targets=spell.targets,
                     complete=bool(spell.effects), sorcery="sorcery" in d.types)
        sa.cost = spell.cost
        abilities.append(sa)
    return abilities


def translate_file(path, d):
    return translate_card(parse_card_source(Path(path).read_text(encoding="utf-8", errors="ignore")), d)
