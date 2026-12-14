"""Guided Commander deck building: composition targets, synergy tags, community reference decks, saving.

Reference decks are public community lists from Archidekt (fetched only when the player asks, then cached),
plus the curated lists in mtgengine/decklists that were pulled from there earlier.
"""
from __future__ import annotations

import functools
import json
import math
import re
import threading
import time
import unicodedata
import zipfile
from pathlib import Path

from .decks import DECK_DIR, _get_json, search_archidekt
from .deckinfo import lookup
from .xmbridge import BRIDGE
from .xmtutor import _db

DATA = Path(__file__).parent / "data"
CACHE = DATA / "refdecks"
BASICS = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}

# key, title, target, lesson. Targets are common community rules of thumb, not rules of the game.
CATEGORIES = [
    ("lands", "Lands", 37, "Lands are your mana. With about 37 in 99 cards you usually see one every turn early on. Too few and you sit with cards you cannot cast. Include enough sources of each color, and avoid too many that enter tapped."),
    ("ramp", "Ramp", 10, "Ramp gets you ahead of one land per turn: mana rocks, mana creatures and land search. Favor cheap ramp (mana value 2 or less) so you cast your commander early."),
    ("draw", "Card draw", 10, "In a long four-player game you run out of cards. Repeatable draw tied to your plan beats one-off draw."),
    ("removal", "Targeted removal", 8, "Answers for the one thing that will beat you. Instants are best: hold them until it matters. Cover creatures and also artifacts and enchantments."),
    ("wipes", "Board wipes", 3, "Your reset button when an opponent's board outclasses yours. Prefer ones your own deck survives."),
    ("synergy", "Plan and synergy", 25, "The cards that make your deck yours. Each should either feed your commander's theme (an enabler) or get stronger because of it (a payoff). You want both."),
    ("other", "Finishers and flex", 6, "How you actually win, plus protection for your key pieces. Name your way to win before you finish."),
]

ROLE = {
    "ramp": r"\{T\}[^.\n]*: Add|search your library for [^.]*(land|Forest|Plains|Island|Swamp|Mountain)|you may play an additional land|create [^.]*Treasure",
    "draw": r"draws? (a|two|three|four|five|X|that many|an additional) cards?|draw cards equal|exile the top [^.]*you may play",
    "removal": r"(destroy|exile) target (?!card)|deals? \w+ damage to (any target|target creature)|counter target|target creature gets -\d",
    "wipes": r"(destroy|exile) all (creatures|nonland|permanents|artifacts|enchantments)|(destroy|exile) each (creature|nonland)|all creatures get -|deals? \w+ damage to each creature",
}

# theme: (name, enabler pattern, payoff pattern, how the interaction works)
THEMES = {
    "tokens": ("Tokens", r"create[^.]*creature token", r"creatures you control (get|have)|for each creature you control|whenever (a|another|one or more) (creature|token)[^.]*enters|number of creatures you control", "Token makers give you many bodies; payoffs multiply each body."),
    "sacrifice": ("Sacrifice", r"sacrifice (a|an|another) (creature|artifact|permanent|token)", r"whenever [^.]*(dies|you sacrifice)", "Sacrifice outlets let you cash in a creature at will; death payoffs reward each one."),
    "counters": ("+1/+1 counters", r"\+1/\+1 counter", r"proliferate|for each [^.]*counter|with (a )?\+1/\+1 counters? on|counters would be", "Some cards place counters; others multiply them or reward creatures that have them."),
    "spells": ("Instants and sorceries", r"(instant|sorcery) (card|spell)|copy target", r"whenever you cast (an instant|a noncreature)|magecraft", "Payoffs trigger on every cheap spell, so cheap draw and removal do double duty."),
    "lifegain": ("Life gain", r"you gain \w+ life|lifelink", r"whenever you gain life", "Every instance of life gain triggers the payoff, so many small gains beat one big one."),
    "graveyard": ("Graveyard", r"\bmill|discard (a|your)|surveil", r"from (your|a) graveyard", "First fill the graveyard, then use it as a second hand."),
    "etb": ("Enter-the-battlefield", r"when(ever)? [^.]*enters[^.]*,", r"exile [^.]*return (it|that card|them) to the battlefield|triggers an additional time", "Blinking or doubling lets you reuse an enter ability."),
    "attack": ("Attacking", r"haste|can't be blocked|menace|flying|extra combat|additional combat", r"whenever [^.]*attacks?|deals combat damage to a player", "Evasion and haste make sure your attack triggers actually happen."),
    "landfall": ("Lands matter", r"search your library for [^.]*land|additional land|land cards? from your (hand|graveyard) onto", r"landfall|whenever (a|one or more) lands? [^.]*enters|for each land you control", "Extra land drops and land search trigger every landfall payoff again."),
    "discard": ("Discard", r"discard (a|one|two|your hand|that card)|each (player|opponent) discards", r"whenever [^.]*discards?|madness", "Looting and discard outlets turn dead cards into triggers."),
    "enchantments": ("Enchantments", r"enchantment (card|spell|token)|\bAura\b", r"constellation|whenever [^.]*enchantment|for each enchantment|enchanted creature you control", "Each enchantment feeds the payoffs, so auras and static effects do double duty."),
    "equipment": ("Equipment", r"\bequip\b|equipment card", r"equipped creatures?|whenever [^.]*(becomes equipped|equipment)|for each equipment|equipment you control", "Gear stays when a creature dies; payoffs reward creatures that carry it."),
    "flyers": ("Flying", r"create [^.]*with flying|(gains?|have|has) flying", r"creatures? (you control )?with flying", "An air force is hard to block; some cards reward every flyer."),
    "artifacts": ("Artifacts", r"create [^.]*(Treasure|Clue|Food|artifact)", r"whenever (an|one or more) artifacts?|for each artifact|artifacts you control", "Cheap artifacts are the fuel; payoffs count or watch them."),
}


def _clean(text: str) -> str:
    return re.sub(r"\([^)]*\)", "", text or "")


def card(name: str) -> dict | None:
    r = lookup(_db(), name)
    if not r:
        return None
    n, cost, cmc, tline, text, ci, legal, p, t = r
    return {"name": n, "cost": cost or "", "cmc": cmc or 0, "type": tline or "", "text": text or "",
            "ci": "".join(x for x in "WUBRG" if x in (ci or "")), "legal": legal}


def parts(spec: str) -> list[str]:
    """A commander spec is one name, or two partner commanders joined with " + "."""
    return [p.strip() for p in spec.split(" + ") if p.strip()]


def can_pair(a: dict, b: dict) -> bool:
    """Two commanders together: Partner, Partner with, Friends forever, Background, Doctor's companion (CR 702.124)."""
    def has(c, pat):
        return bool(re.search(pat, c["text"], re.I | re.M))
    if a["name"] == b["name"]:
        return False
    for x, y in ((a, b), (b, a)):
        if has(x, "Partner with " + re.escape(y["name"])):
            return True
        if has(x, "Choose a Background") and "Background" in y["type"]:
            return True
        if has(x, "Doctor's companion") and "Time Lord Doctor" in y["type"]:
            return True
    return any(has(a, pat) and has(b, pat) for pat in (r"^Partner(?! with)(?!\w)(?!\s*—)", r"^(Partner\s*—\s*)?Friends forever"))


def leader(spec: str) -> dict | None:
    """The commander (or legal pair) seen as one thing: combined text and color identity."""
    cs = [card(n) for n in parts(spec)]
    if not cs or len(cs) > 2 or any(c is None for c in cs) or (len(cs) == 2 and not can_pair(*cs)):
        return None
    return {**cs[0], "name": " + ".join(c["name"] for c in cs), "text": "\n".join(c["text"] for c in cs),
            "ci": "".join(k for k in "WUBRG" if any(k in c["ci"] for c in cs)), "parts": cs}


NOBODY = {"name": "", "cost": "", "cmc": 0, "type": "", "text": "", "ci": "WUBRG", "legal": "legal", "parts": []}


def boss(spec: str) -> dict | None:
    return leader(spec) if (spec or "").strip() else NOBODY


def partners_for(name: str, q: str = "") -> list[dict]:
    first = card(name)
    if not first:
        return []
    rows = _db().execute("select name from oracle where commander_legal='legal' and (oracle_text like '%Partner%' or oracle_text like '%Friends forever%' "
                         "or oracle_text like '%Background%' or oracle_text like '%Doctor%' or type_line like '%Background%' or type_line like '%Doctor%') "
                         "and name like ? order by name", (f"%{q.strip()}%",)).fetchall()
    out = []
    for (n,) in rows:
        c = card(n)
        if c and can_pair(first, c) and playable(c["name"]):
            out.append(c)
            if len(out) >= 40:
                break
    return out


def tribe_of(commander: dict) -> list[str]:
    """Creature types the commander's own text cares about."""
    if len(commander.get("parts", [])) == 2:
        return sorted({s for c in commander["parts"] for s in tribe_of(c)})
    text = _clean(commander["text"]).replace(commander["name"], "")
    text = re.sub(r"creates? [^.]*?tokens?", "", text)  # the types of tokens it makes are not a tribe it rewards
    subs = commander["type"].split("—")[-1].split() if "—" in commander["type"] else []
    return [s for s in subs if re.search(rf"\b{s}s?\b", text)]


def tags(c: dict, tribe: list[str]) -> dict:
    text = _clean(c["text"])
    land = "Land" in c["type"].split("//")[0]
    roles = ["lands"] if land else [k for k, pat in ROLE.items() if re.search(pat, text, re.I)]
    if "wipes" in roles and "removal" in roles:
        roles.remove("removal")
    themes = {}
    for key, (_, en, pay, _why) in THEMES.items():
        side = [s for s, pat in (("enabler", en), ("payoff", pay)) if re.search(pat, text, re.I)]
        if side and not (land and key != "sacrifice"):
            themes[key] = side
    for s in tribe:
        pay = bool(re.search(rf"\b{s}s?\b", text))
        body = s in c["type"]
        if pay or body:
            themes["tribe:" + s] = (["enabler"] if body else []) + (["payoff"] if pay else [])
    return {"roles": roles, "themes": themes}


def commander_themes(cmdr: dict) -> list[str]:
    t = tags(cmdr, tribe_of(cmdr))["themes"]
    return sorted(t, key=lambda k: (not k.startswith("tribe:"), "payoff" not in t[k]))


def theme_name(k: str) -> str:
    return k.split(":")[1] + " tribal" if k.startswith("tribe:") else THEMES[k][0]


def theme_why(k: str) -> str:
    return f"{plural(k.split(':')[1])} are the bodies; cards that mention them reward each one." if k.startswith("tribe:") else THEMES[k][3]


def search_commanders(q: str, limit: int = 30) -> list[dict]:
    q = q.strip()
    if not q:
        return []
    rows = _db().execute("select name from oracle where can_be_commander=1 and commander_legal='legal' and (name like ? or type_line like ? or oracle_text like ?) "
                         "order by (name like ?) desc, name limit ?", (f"%{q}%",) * 3 + (q + "%", limit)).fetchall()
    return [card(r[0]) for r in rows]


def profile(name: str) -> dict:
    c = leader(name)
    if not c:
        return {"error": "unknown commander"}
    keys = commander_themes(c)
    solo = c["parts"][0]
    return {"commander": c, "canPartner": len(c["parts"]) == 1 and bool(partners_for(solo["name"])), "themes": [{"key": k, "name": theme_name(k), "why": theme_why(k)} for k in keys],
            "categories": [{"key": k, "title": t, "target": n, "lesson": x} for k, t, n, x in CATEGORIES]}


# ------------------------------------------------------------------ community reference decks
_fetch_lock = threading.Lock()


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60]


def _front(n: str) -> str:
    return n.split(" // ")[0].lower()


def _bundled(commander: str) -> list[dict]:
    out = []
    for f in DECK_DIR.glob("*.txt"):
        meta, cmd, cards, zone = {}, [], {}, ""
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.startswith("#"):
                k, _, v = ln[1:].partition(":")
                meta.setdefault(k.strip(), v.strip())
            elif ln.rstrip() in ("Commander:", "Deck:"):
                zone = ln.rstrip()[:-1]
            elif ln.strip() and zone == "Commander":
                cmd.append(ln.strip())
            elif ln.strip() and zone == "Deck":
                n, _, name = ln.partition(" ")
                cards[name.strip()] = int(n)
        if cmd and _front(parts(commander)[0]) in map(_front, cmd):
            out.append({"name": meta.get("name", f.stem), "url": meta.get("source", ""), "views": None, "cards": cards})
    return out


def _archidekt(commander: str, want: int = 6) -> list[dict]:
    out = []
    mine = {_front(n) for n in parts(commander)}
    short = parts(commander)[0].split(" // ")[0]
    for did, name, views, _size in search_archidekt(short, max(14, want * 3)):
        if len(out) >= want:
            break
        time.sleep(0.7)  # be polite to the site
        try:
            data = _get_json(f"https://archidekt.com/api/decks/{int(did)}/", retries=2)
        except Exception:
            continue
        cmd, cards = [], {}
        excluded = {c["name"] for c in data.get("categories", []) if not c.get("includedInDeck", True)} | {"Sideboard", "Maybeboard"}
        for e in data.get("cards", []):
            cats = e.get("categories") or []
            n = e["card"]["oracleCard"]["name"]
            if "Commander" in cats:
                cmd.append(n)
            elif not (cats and cats[0] in excluded):
                cards[n] = cards.get(n, 0) + e.get("quantity", 1)
        total = sum(cards.values()) + len(cmd)
        if cmd and len(cmd) <= 2 and mine <= set(map(_front, cmd)) and 99 <= total <= 101:
            out.append({"name": name, "url": f"https://archidekt.com/decks/{did}", "views": views, "cards": cards, "commanders": cmd})
    return out


def references(commander: str, deep: bool = False) -> dict:
    c = leader(commander)
    if not c:
        return {"error": "unknown commander", "decks": []}
    f = CACHE / f"{_slug(c['name'])}{'_deep' if deep else ''}.json"
    error = ""
    with _fetch_lock:
        if f.exists():
            found = json.loads(f.read_text(encoding="utf-8"))
        else:
            try:
                found = _archidekt(c["name"], 20 if deep else 6)
                if found:
                    CACHE.mkdir(parents=True, exist_ok=True)
                    f.write_text(json.dumps(found), encoding="utf-8")
            except Exception as e:
                found, error = [], f"Archidekt could not be reached ({type(e).__name__})."
    local = [d for d in _bundled(c["name"]) if d["url"] not in {x["url"] for x in found}]
    decks = local + found
    tribe = tribe_of(c)
    known: dict[str, dict | None] = {}
    freq: dict[str, int] = {}
    averages = {k: 0 for k, *_ in CATEGORIES}
    for d in decks:
        for name, q in d["cards"].items():
            if name not in known:
                known[name] = card(name)
            k = known[name]
            if not k:
                continue
            if "Basic" not in k["type"]:
                freq[k["name"]] = freq.get(k["name"], 0) + 1
            for role in tags(k, tribe)["roles"]:
                averages[role] += q
    n = len(decks)
    return {"decks": [{"name": d["name"], "url": d["url"], "views": d["views"], "size": sum(d["cards"].values())} for d in decks],
            "freq": sorted(freq.items(), key=lambda x: (-x[1], x[0]))[:250], "n": n, "error": error,
            "averages": {k: round(v / n, 1) for k, v in averages.items() if n and k in ("lands", "ramp", "draw", "removal", "wipes")}}


# ------------------------------------------------------------------ suggestions, analysis, saving
def _key(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.split(" // ")[0]).lower()
    return re.sub(r"[^a-z0-9]", "", plain)


@functools.lru_cache(maxsize=1)
def _engine_names() -> frozenset:
    """Card classes inside the XMage jar the game actually runs."""
    listing = BRIDGE / "playable.txt"      # shipped by the Android app, which has no jar to open
    if listing.exists():
        return frozenset(listing.read_text(encoding="utf-8").split())
    jar = next((BRIDGE / "target" / "lib").glob("mage-sets*.jar"), None)
    if not jar:
        return frozenset()
    with zipfile.ZipFile(jar) as z:
        return frozenset(n.rsplit("/", 1)[1][:-6].lower() for n in z.namelist()
                         if n.startswith("mage/cards/") and n.endswith(".class") and "$" not in n)


def playable(name: str) -> bool:
    known = _engine_names()
    return not known or _key(name) in known or name in BASICS.values() or name.startswith("Snow-Covered") or name == "Wastes"


@functools.lru_cache(maxsize=1)
def _all_cards() -> tuple:
    """Every legal, engine-supported card the top-up suggestions draw from, cheapest first (loaded once)."""
    rows = _db().execute("select name,mana_cost,cmc,type_line,oracle_text,color_identity,commander_legal from oracle "
                         "where commander_legal='legal' and layout in ('normal','modal_dfc','adventure','split') order by cmc, name").fetchall()
    return tuple({"name": n, "cost": m or "", "cmc": v or 0, "type": t or "", "text": x or "", "ci": "".join(k for k in "WUBRG" if k in (ci or "")), "legal": lg}
                 for n, m, v, t, x, ci, lg in rows if playable(n) and "Basic" not in (t or ""))


@functools.lru_cache(maxsize=1)
def _by_name() -> dict:
    return {c["name"]: c for c in _all_cards()}


def plural(word: str) -> str:
    return {"Elf": "Elves", "Dwarf": "Dwarves", "Wolf": "Wolves", "Mouse": "Mice", "Fungus": "Fungi", "Merfolk": "Merfolk", "Octopus": "Octopuses"}.get(word, word + "s")


def warm() -> None:
    """Read every card once in the background, so the first suggestion does not keep the player waiting."""
    def run():
        for c in _all_cards():
            _base(c["name"])
    threading.Thread(target=run, daemon=True).start()


def _legal_for(c: dict, cmdr: dict) -> bool:
    return c["legal"] == "legal" and set(c["ci"]) <= set(cmdr["ci"])


def _load(cards: dict, tribe: list[str]) -> list[dict]:
    out = []
    for name, q in cards.items():
        c = card(name)
        if c:
            c["_t"], c["qty"] = tags(c, tribe), int(q)
            out.append(c)
    return out


# ------------------------------------------------------------------ the brains: score, relate, compare
_TARGET = {k: n for k, _t, n, _x in CATEGORIES}
_TITLE = {k: t for k, t, _n, _x in CATEGORIES}


@functools.lru_cache(maxsize=1)
def _creature_types() -> frozenset:
    out = set()
    for (t,) in _db().execute("select type_line from oracle where type_line like '%Creature%—%'"):
        out.update(w for w in t.split("//")[0].split("—")[-1].split() if len(w) > 2)
    return frozenset(out)


@functools.lru_cache(maxsize=40000)
def _base(name: str) -> tuple:
    """Roles and themes of a card on its own, plus the creature types it rewards (worked out once per card)."""
    c = _by_name().get(name) or card(name)
    t = tags(c, [])
    text = _clean(c["text"]).replace(c["name"], "")
    text = re.sub(r"creates? [^.]*?tokens?", "", text)
    types = _creature_types()
    rewards = frozenset(w for w in (re.sub(r"(ves)$", "f", x) if x.endswith("ves") else x.rstrip("s") for x in re.findall(r"\b[A-Z][a-z]+\b", text)) if w in types)
    body = frozenset(c["type"].split("//")[0].split("—")[-1].split()) if "Creature" in c["type"] else frozenset()
    return tuple(t["roles"]), {k: tuple(v) for k, v in t["themes"].items()}, rewards, body


def _colors_made(c: dict, cmdr: dict) -> int:
    if re.search(r"any color|any type", c["text"], re.I):
        return len(cmdr["ci"])
    made = {k for k in cmdr["ci"] if BASICS[k] in c["type"] or re.search(r"Add [^.]*\{" + k + r"\}", c["text"])}
    fetch = re.search(r"search your library for ([^.]*?(land|Forest|Plains|Island|Swamp|Mountain)[^.,]*)", c["text"], re.I)
    if fetch:
        named = {k for k in BASICS if BASICS[k] in fetch.group(1)}
        made |= named & set(cmdr["ci"]) if named else set(list(cmdr["ci"])[:2])
    return len(made)


class Context:
    """Everything a card is judged against: the commander, what is already in the list, and how others build it."""

    def __init__(self, commander: str, cards: dict, freq: list = (), n: int = 0, theme: str = ""):
        self.theme = theme.strip()
        self.match = theme_matcher(self.theme)
        self.cmdr = boss(commander) or NOBODY
        self.tribe = tribe_of(self.cmdr) if self.cmdr["parts"] else []
        self.deck = _load(cards, self.tribe)
        self.have = {d["name"] for d in self.deck} | {c["name"] for c in self.cmdr["parts"]}
        self.freq, self.n = dict(freq or []), n
        self.wanted = tags(self.cmdr, self.tribe)["themes"] if self.cmdr["parts"] else {}
        self.counts = {k: 0 for k, *_ in CATEGORIES}
        self.sides: dict[str, dict[str, list]] = {}
        self.rewards: dict[str, list] = {}
        self.bodies: dict[str, list] = {}
        for d in self.deck:
            roles = d["_t"]["roles"]
            for r in roles:
                self.counts[r] += d["qty"]
            if not roles:
                self.counts["synergy" if set(self.wanted) & set(d["_t"]["themes"]) else "other"] += d["qty"]
        for d in self.deck + self.cmdr["parts"]:
            _r, themes, rewards, body = _base(d["name"])
            for k, ss in themes.items():
                for side in ss:
                    self.sides.setdefault(k, {}).setdefault(side, []).append(d["name"])
            for t in rewards:
                self.rewards.setdefault(t, []).append(d["name"])
            for t in body:
                self.bodies.setdefault(t, []).append(d["name"])

    def judge(self, c: dict) -> dict:
        roles, themes, rewards, body = _base(c["name"])
        score, why, against, partners = 0.0, [], [], []
        land = "Land" in c["type"].split("//")[0]
        for r in roles:
            gap = max(0.0, 1 - self.counts[r] / _TARGET[r])
            score += 0.5 + 2.5 * gap * (0 if r == "lands" else 1)
            why.append(f"Fills the “{_TITLE[r]}” job" + (f" (you have {self.counts[r]} of about {_TARGET[r]})." if self.deck else "."))
        for k, ss in themes.items():
            theirs = self.sides.get(k, {})
            match = sorted({x for s in ss for other, xs in theirs.items() if other != s for x in xs} - {c["name"]})
            if k in self.wanted:
                opposite = any(x != y for x in ss for y in self.wanted[k])
                score += 4.5 if opposite else 2.5
                why.append(f"{'Feeds' if 'enabler' in ss else 'Pays off'} your commander's {theme_name(k)} theme. {theme_why(k)}")
            if match:
                score += min(3.0, len(match) * 0.35)
                partners.append({"theme": theme_name(k), "cards": match[:8], "why": theme_why(k)})
        for t in body:
            if t in self.rewards:
                others = sorted(set(self.rewards[t]) - {c["name"]})
                if others:
                    score += min(5.0, 1.5 + 0.4 * len(others))
                    why.append(f"{'An' if t[0] in 'AEIOU' else 'A'} {t}: {len(others)} of your cards reward {plural(t)}.")
                    partners.append({"theme": t + " tribal", "cards": others[:8], "why": theme_why("tribe:" + t)})
        for t in rewards:
            have = sorted(set(self.bodies.get(t, [])) - {c["name"]})
            if have:
                score += min(5.0, 0.4 * len(have))
                why.append(f"Rewards {plural(t)}, and you run {len(have)}.")
                partners.append({"theme": t + " tribal", "cards": have[:8], "why": theme_why("tribe:" + t)})
        if self.match and self.match(c):
            score += 6
            why.insert(0, f"Fits your “{self.theme}” theme.")
        uses = self.freq.get(c["name"], 0)
        if uses and self.n:
            score += 7 * uses / self.n
            why.append(f"In {uses} of {self.n} community decks for this commander.")
        if land:
            made = _colors_made(c, self.cmdr)
            score += made * 1.6 if len(self.cmdr["ci"]) > 1 else made * 0.5
            if made > 1:
                why.append(f"Makes {made} of your colors.")
            if re.search(r"spend this mana only", c["text"], re.I):
                score -= 1.5
                against.append("Some of its mana can only be spent on certain things.")
        else:
            score += 1.0 if c["cmc"] <= 2 else -1.5 if c["cmc"] >= 6 else 0
        if c["cmc"] >= 6:
            against.append("Expensive: it will often sit in your hand early.")
        if re.search(r"enters (the battlefield )?tapped", c["text"], re.I):
            score -= 1.0
            against.append("Can enter tapped, which slows that turn down.")
        if not roles and not partners and not set(themes) & set(self.wanted) and not land:
            score -= 2
            against.append("No clear job or link to your deck that I can detect. Ask what it is for.")
        if self.cmdr["parts"] and not set(c["ci"]) <= set(self.cmdr["ci"]):
            against.append("Outside your commander's color identity.")
        if c["legal"] != "legal":
            against.append("Not legal in Commander.")
        merged: dict = {}
        for p in partners:
            m = merged.setdefault(p["theme"], {**p, "cards": []})
            m["cards"] = list(dict.fromkeys(m["cards"] + p["cards"]))[:8]
        partners = list(merged.values())
        stars = 5 if score >= 11 else 4 if score >= 7.5 else 3 if score >= 4.5 else 2 if score >= 2 else 1
        names = list(themes) + ["tribe:" + t for t in rewards]
        return {**{k: c[k] for k in ("name", "cost", "cmc", "type", "text")}, "roles": list(roles), "themes": [theme_name(k) for k in names],
                "why": why, "against": against, "partners": partners, "uses": uses, "score": round(score, 2), "stars": stars}


# ------------------------------------------------------------------ building to a theme, one card at a time
_ALIASES = {"token": "tokens", "sacrifice": "sacrifice", "aristocrats": "sacrifice", "counter": "counters", "+1/+1": "counters",
            "spellslinger": "spells", "spells": "spells", "lifegain": "lifegain", "life": "lifegain", "reanimator": "graveyard",
            "graveyard": "graveyard", "blink": "etb", "attack": "attack", "aggro": "attack", "artifact": "artifacts",
            "landfall": "landfall", "discard": "discard", "enchantress": "enchantments", "enchantment": "enchantments",
            "voltron": "equipment", "equipment": "equipment", "flying": "flyers", "flyers": "flyers"}


def theme_matcher(theme: str):
    """A test for "does this card belong to the player's theme", from their own words; None when there is none."""
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9+/']+", theme or "") if len(w) > 2][:5]
    words = [w for w in words if w not in ("the", "and", "with", "deck", "theme", "tribal")]
    if not words:
        return None
    types = {t.lower(): t for t in _creature_types()}
    tribes, keys, plain = set(), set(), []
    for w in words:
        single = {"elves": "elf", "dwarves": "dwarf", "wolves": "wolf"}.get(w, w if w in types else w.rstrip("s"))
        if single in types:
            tribes.add(types[single])
        elif w in _ALIASES or w.rstrip("s") in _ALIASES:
            keys.add(_ALIASES.get(w) or _ALIASES[w.rstrip("s")])
        else:
            plain.append(re.compile(r"\b" + re.escape(w.rstrip("s")), re.I))

    def match(c: dict) -> bool:
        _roles, themes, rewards, body = _base(c["name"])
        return bool(tribes & (rewards | body)) or bool(keys & set(themes)) or any(p.search(c["name"] + " " + c["type"] + " " + c["text"]) for p in plain)

    return match


def theme_commanders(theme: str, limit: int = 12) -> list[dict]:
    match = theme_matcher(theme)
    if not match:
        return []
    out = []
    for (name,) in _db().execute("select name from oracle where can_be_commander=1 and commander_legal='legal'"):
        c = card(name)
        if c and playable(c["name"]) and match(c):
            _r, themes, rewards, _b = _base(c["name"])
            # commanders that reward the theme lead; ones that only happen to belong to it follow
            payoff = sum(2 for v in themes.values() if "payoff" in v) + 3 * len(rewards)
            out.append((payoff, -c["cmc"], c))
    out.sort(key=lambda x: (-x[0], -x[1], x[2]["name"]))
    return [x[2] for x in out[:limit]]


_WHY_SLOT = {"ramp": "Cheap mana comes first: it gets everything else out sooner.", "synergy": "Now the heart of the deck: cards that carry your plan.",
             "draw": "Keep the cards coming so the plan does not run dry.", "removal": "You need answers for what the others do.",
             "wipes": "One reset button for when you fall behind.", "lands": "Special lands next; basics come after.",
             "other": "A way to finish the game.", "all": "The jobs are covered: take the best cards left."}


def next_pick(commander: str, cards: dict, theme: str = "", skip: list = (), freq: list = (), n: int = 0) -> dict:
    """The next slot to fill and three cards to choose between."""
    cmdr = leader(commander)
    if not cmdr:
        return {"error": "Choose a commander first."}
    ctx = Context(commander, cards, freq, n, theme)
    total = len(cmdr["parts"]) + sum(d["qty"] for d in ctx.deck)
    if total >= 100:
        return {"done": True, "total": total}
    counts = ctx.counts
    lands = sum(d["qty"] for d in ctx.deck if "Land" in d["type"].split("//")[0])
    special = sum(d["qty"] for d in ctx.deck if "Land" in d["type"] and "Basic" not in d["type"])
    cap = min(12, 4 * len(cmdr["ci"])) if len(cmdr["ci"]) > 1 else 4
    open_slots = [(counts[k] / _TARGET[k], i, k) for i, k in enumerate(("ramp", "synergy", "draw", "removal", "wipes", "other"))
                  if counts[k] < _TARGET[k]]
    if special < cap and lands < _TARGET["lands"]:
        open_slots.append((special / cap, 6, "lands"))
    if open_slots:
        slot = min(open_slots)[2]
    elif lands < _TARGET["lands"]:
        return {"basics": True, "total": total, "slot": "lands", "why": f"Time for basic lands: {_TARGET['lands'] - lands} more."}
    else:
        slot = "all"
    seen = set(skip)
    picks = []
    for category in (slot, "all"):
        found = suggest(commander, category, cards, freq, n, limit=3 + len(seen), theme=theme)["cards"]
        picks = [c for c in found if c["name"] not in seen][:3]
        if picks:
            break
    return {"slot": slot, "why": _WHY_SLOT[slot], "options": picks, "total": total,
            "have": counts.get(slot), "target": _TARGET.get(slot)}


def _category_fit(ctx: Context, c: dict, category: str) -> bool:
    roles, themes, rewards, body = _base(c["name"])
    land = "Land" in c["type"].split("//")[0]
    linked = bool(set(themes) & set(ctx.wanted)) or bool(body & set(ctx.tribe)) or bool(rewards & set(ctx.tribe))
    if category == "synergy":
        return not land and linked and not roles
    if category == "other":
        return not land and not roles and not linked
    return category in ("", "all") or category in roles


def _wanted_type(c: dict, kind: str) -> bool:
    return not kind or kind in c["type"]


def suggest(commander: str, category: str, cards: dict, freq: list, n: int, q: str = "", kind: str = "",
            maxcmc: int | None = None, sort: str = "fit", limit: int = 36, theme: str = "") -> dict:
    ctx = Context(commander, cards, freq, n, theme)
    cmdr = ctx.cmdr

    def allowed(c):
        return (c["name"] not in ctx.have and _legal_for(c, cmdr) and _wanted_type(c, kind)
                and (maxcmc is None or c["cmc"] <= maxcmc) and _category_fit(ctx, c, category))

    pool: dict = {}
    if q.strip():
        words = [w for w in q.split() if w][:6]
        cond = " and ".join("(name like ? or oracle_text like ? or type_line like ?)" for _ in words)
        args = [f"%{w}%" for w in words for _ in range(3)]
        for (name,) in _db().execute(f"select name from oracle where {cond} order by (name like ?) desc, name limit 600", args + [q.strip() + "%"]):
            c = card(name)
            if c and allowed(c) and playable(c["name"]):
                pool[c["name"]] = c
    else:
        for name in ctx.freq:
            c = card(name)
            if c and allowed(c) and playable(c["name"]) and "Basic" not in c["type"]:
                pool[c["name"]] = c
        for c in _all_cards():
            if allowed(c):
                pool[c["name"]] = c
    items = [ctx.judge(c) for c in pool.values()]
    orders = {"fit": lambda x: (-x["score"], x["cmc"], x["name"]), "cheap": lambda x: (x["cmc"], -x["score"], x["name"]),
              "popular": lambda x: (-x["uses"], -x["score"], x["name"]), "name": lambda x: x["name"]}
    items.sort(key=orders.get(sort, orders["fit"]))
    return {"cards": items[:limit], "total": len(items)}


def related(commander: str, name: str, cards: dict, freq: list = (), n: int = 0) -> dict:
    """Cards that work with one particular card, grouped by the way they work together."""
    base = card(name)
    if not base:
        return {"error": "unknown card", "groups": []}
    ctx = Context(commander, cards, freq, n)
    _roles, themes, rewards, body = _base(base["name"])
    wants: list = []          # (title, why, test)
    for k, sides in themes.items():
        need = "payoff" if "enabler" in sides else "enabler"
        wants.append((f"{theme_name(k)}: {need}s for it", theme_why(k), lambda t, r, b, k=k, need=need: need in t.get(k, ())))
        if len(sides) == 2:
            wants.append((f"{theme_name(k)}: enablers for it", theme_why(k), lambda t, r, b, k=k: "enabler" in t.get(k, ())))
    for t in sorted(rewards)[:3]:
        wants.append((f"{plural(t)} it rewards", theme_why("tribe:" + t), lambda th, r, b, t=t: t in b))
    for t in sorted(body)[:3]:
        wants.append((f"Cards that reward {plural(t)}", theme_why("tribe:" + t), lambda th, r, b, t=t: t in r))
    found = [[] for _ in wants]
    for c in _all_cards():
        if c["name"] == base["name"] or c["name"] in ctx.have or not _legal_for(c, ctx.cmdr):
            continue
        _r, th, rw, bd = _base(c["name"])
        for i, (_t, _w, test) in enumerate(wants):
            if test(th, rw, bd):
                found[i].append(c)
    groups = []
    for (title, why, _test), pool in zip(wants, found):
        best = sorted((ctx.judge(c) for c in pool), key=lambda x: (-x["score"], x["cmc"], x["name"]))[:8]
        if best:
            groups.append({"title": title, "why": why, "cards": best})
    return {"card": ctx.judge(base), "groups": groups[:6], "inDeck": base["name"] in ctx.have}


def compare_cards(commander: str, names: list, cards: dict, freq: list = (), n: int = 0) -> dict:
    ctx = Context(commander, cards, freq, n)
    rows = [ctx.judge(c) for c in (card(x) for x in names[:4]) if c]
    notes = []
    if len(rows) > 1:
        best = max(rows, key=lambda r: r["score"])
        cheap = min(rows, key=lambda r: r["cmc"])
        notes.append(f"For this deck {best['name']} fits best.")
        if cheap["name"] != best["name"] and cheap["cmc"] < best["cmc"]:
            notes.append(f"{cheap['name']} is cheaper (mana value {cheap['cmc']:g} against {best['cmc']:g}), so it comes down earlier.")
        jobs = [set(r["roles"]) for r in rows]
        if not set.intersection(*jobs):
            notes.append("They do different jobs, so this is not a straight swap.")
    for r in rows:
        r["inDeck"] = r["name"] in ctx.have
    return {"cards": rows, "notes": notes}


def summary(commander: str, cards: dict) -> dict:
    a = analyze(commander, cards)
    deck = a["cards"]
    spells = [(d["cmc"], d["qty"]) for d in deck if "Land" not in d["type"].split("//")[0]]
    n = sum(q for _c, q in spells)
    types: dict = {}
    for d in deck:
        kind = next((k for k in ("Land", "Creature", "Planeswalker", "Instant", "Sorcery", "Artifact", "Enchantment") if k in d["type"].split("//")[0]), "Other")
        types[kind] = types.get(kind, 0) + d["qty"]
    return {"commander": commander, "total": a["total"], "counts": a["counts"], "curve": a["curve"], "types": types,
            "avg": round(sum(c * q for c, q in spells) / n, 2) if n else 0, "themes": [c["theme"] for c in a["combos"]],
            "odds": a["odds"], "names": {d["name"]: d["qty"] for d in deck}}


def compare_decks(commander: str, cards: dict, deck_id: str) -> dict:
    other = load_deck(deck_id)
    if other.get("error"):
        return other
    a, b = summary(commander, cards), summary(other["commander"], other["cards"])
    ctx = Context(commander, cards)
    theirs = [ctx.judge(card(x)) for x in b["names"] if x not in a["names"] and card(x) and "Basic" not in card(x)["type"]]
    theirs = [x for x in theirs if _legal_for(card(x["name"]), ctx.cmdr)]
    theirs.sort(key=lambda x: -x["score"])
    return {"a": a, "b": b, "name": other["id"], "shared": sorted(set(a["names"]) & set(b["names"])),
            "onlyA": sorted(set(a["names"]) - set(b["names"])), "onlyB": theirs[:30]}


def compare_many(decks: list) -> dict:
    """Up to four lists side by side. Each entry is {name, commander, cards} or {id} for a deck on the table."""
    out = []
    for d in decks[:4]:
        if d.get("id"):
            x = load_deck(d["id"])
            if x.get("error"):
                continue
            d = {**x, "name": x["id"]}
        s = summary(d.get("commander", ""), d.get("cards", {}))
        s["name"] = d.get("name") or d.get("commander") or "list"
        out.append(s)
    shared = sorted(set.intersection(*[set(s["names"]) for s in out])) if len(out) > 1 else []
    return {"decks": out, "shared": shared}


def saved_decks() -> list[dict]:
    out = []
    for f in sorted((BRIDGE / "decks").glob("*.txt")):
        cmd = [re.sub(r"^SB:\s*\d+\s*", "", ln).strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.startswith("SB:")]
        out.append({"id": f.stem, "commander": " + ".join(cmd), "mine": f.stem.startswith("my_")})
    return out


def import_text(text: str) -> dict:
    """A pasted list: '1 Sol Ring' or 'Sol Ring' per line; 'SB:' or a 'Commander' heading marks the commander."""
    cards: dict = {}
    cmd, unknown, zone = [], [], "deck"
    for raw in str(text).splitlines()[:400]:
        line = raw.strip()
        if not line or line.startswith(("#", "//")):
            continue
        head = line.rstrip(":").lower()
        if head in ("commander", "commanders", "deck", "mainboard", "sideboard", "maybeboard"):
            zone = "commander" if head.startswith("commander") else "skip" if head in ("sideboard", "maybeboard") else "deck"
            continue
        sb = line.upper().startswith("SB:")
        if sb:
            line = line[3:].strip()
        m = re.match(r"(?:(\d+)\s*[xX]?\s+)?(.+?)(?:\s+\([A-Z0-9]{2,6}\)\s*[\w-]*)?(?:\s+\*\w+\*)?$", line)
        qty, name = int(m.group(1) or 1), m.group(2).strip()
        c = card(name)
        if not c:
            unknown.append(name)
        elif sb or zone == "commander":
            cmd.append(c["name"])
        elif zone != "skip":
            cards[c["name"]] = cards.get(c["name"], 0) + min(qty, 99)
    spec = " + ".join(cmd[:2])
    if spec and not leader(spec):
        spec = cmd[0] if leader(cmd[0]) else ""
    for x in cmd:
        if x not in parts(spec):
            cards[x] = cards.get(x, 0) + 1
    return {"commander": spec, "cards": cards, "unknown": unknown[:20]}


def load_deck(deck_id: str) -> dict:
    f = BRIDGE / "decks" / f"{deck_id}.txt"
    if not re.fullmatch(r"[a-z0-9_]+", deck_id or "") or not f.exists():
        return {"error": "unknown deck"}
    return {"id": deck_id, **import_text(f.read_text(encoding="utf-8"))}


def complete(commander: str, cards: dict, freq: list = (), n: int = 0) -> dict:
    """Fill the gaps up to 100 cards with the best-scoring picks, job by job, then basic lands."""
    cmdr = leader(commander)
    if not cmdr:
        return {"add": {}, "error": "Choose a commander first."}
    deck = dict(cards)

    def total():
        return len(cmdr["parts"]) + sum(deck.values())

    def take(category: str, want: int):
        want = min(want, 100 - total())
        if want > 0:
            for x in suggest(commander, category, deck, freq, n, limit=want)["cards"]:
                deck[x["name"]] = 1

    for category in ("ramp", "draw", "removal", "wipes", "synergy"):
        take(category, _TARGET[category] - Context(commander, deck).counts[category])
    lands = Context(commander, deck).counts["lands"]
    special = min(12, 4 * len(cmdr["ci"])) if len(cmdr["ci"]) > 1 else 4
    take("lands", min(special, _TARGET["lands"] - lands))
    for name, q in basics_for(commander, deck, _TARGET["lands"])["add"].items():
        deck[name] = deck.get(name, 0) + q
    take("synergy", 100)
    take("all", 100)
    return {"add": {k: v - cards.get(k, 0) for k, v in deck.items() if v > cards.get(k, 0)}}


def _odds(deck_size: int, hits: int, draws: int, at_least: int) -> int:
    """Chance, in percent, of seeing at least `at_least` of `hits` cards in `draws` cards (hypergeometric)."""
    if deck_size < draws or deck_size <= 0:
        return 0
    miss = sum(math.comb(hits, k) * math.comb(deck_size - hits, draws - k) for k in range(at_least))
    return round(100 * (1 - miss / math.comb(deck_size, draws)))


def analyze(commander: str, cards: dict, freq: list = (), n: int = 0) -> dict:
    cmdr = boss(commander)
    if not cmdr:
        return {"error": "unknown commander"}
    tribe = tribe_of(cmdr) if cmdr["parts"] else []
    deck = _load(cards, tribe)
    ctx = Context(commander, cards, freq, n)
    counts = {k: 0 for k, *_ in CATEGORIES}
    curve, sources, pips = [0] * 8, {k: 0 for k in cmdr["ci"]}, {k: 0 for k in cmdr["ci"]}
    themes: dict[str, dict] = {}
    problems, rows = [f"{n}: not found in the card database" for n in cards if not card(n)], []
    wanted = set(commander_themes(cmdr)) if cmdr["parts"] else set()
    for d in deck:
        t, q = d["_t"], d["qty"]
        for r in t["roles"]:
            counts[r] += q
        if not t["roles"]:
            counts["synergy" if wanted & set(t["themes"]) else "other"] += q
        if "Land" in d["type"].split("//")[0]:
            for k in sources:
                if BASICS[k] in d["type"] or re.search(r"any color", d["text"], re.I) or re.search(r"Add [^.]*\{" + k + r"\}", d["text"]):
                    sources[k] += q
        else:
            curve[min(7, int(d["cmc"]))] += q
            for k in pips:
                pips[k] += q * d["cost"].count("{" + k + "}")
        for k, sides in t["themes"].items():
            x = themes.setdefault(k, {"enabler": [], "payoff": []})
            for s in sides:
                x[s].append(d["name"])
        if d["legal"] != "legal":
            problems.append(f"{d['name']} is {'banned' if d['legal'] == 'banned' else 'not legal'} in Commander")
        if not set(d["ci"]) <= set(cmdr["ci"]):
            problems.append(f"{d['name']} is outside {cmdr['name']}'s color identity")
        if q > 1 and "Basic" not in d["type"] and "any number of cards named" not in d["text"]:
            problems.append(f"{d['name']}: only one copy is allowed")
        rows.append({"name": d["name"], "qty": q, "cost": d["cost"], "score": ctx.judge(d)["score"], "cmc": d["cmc"], "type": d["type"], "roles": t["roles"]})
    total = len(cmdr["parts"]) + sum(d["qty"] for d in deck)
    notes = []
    if total != 100:
        notes.append(f"{total}/100 cards. " + (f"{100 - total} to go." if total < 100 else f"Cut {total - 100}."))
    for k, title, target, _ in CATEGORIES[:5]:
        if counts[k] < target * 0.7:
            notes.append(f"{title}: {counts[k]} of about {target}.")
    for k in cmdr["ci"]:
        if pips[k] and counts["lands"] >= 25 and sources[k] < 12 and len(cmdr["ci"]) > 1:
            notes.append(f"Only {sources[k]} land sources of {k}: you may get stuck without that color.")
    combos = []
    for k, x in sorted(themes.items(), key=lambda kv: -min(len(kv[1]["enabler"]), len(kv[1]["payoff"]))):
        if k in wanted or (x["enabler"] and x["payoff"]):
            combos.append({"theme": theme_name(k), "why": theme_why(k), "main": k in wanted, "enablers": x["enabler"], "payoffs": x["payoff"]})
    for c in combos:
        if c["main"] and len(c["enablers"]) + len(c["payoffs"]) >= 8 and (len(c["enablers"]) < 3 or len(c["payoffs"]) < 3):
            notes.append(f"{c['theme']}: {len(c['enablers'])} enablers and {len(c['payoffs'])} payoffs. Balance the two sides.")
    size = sum(d["qty"] for d in deck)
    lands = sum(d["qty"] for d in deck if "Land" in d["type"].split("//")[0])
    odds = []
    if size >= 40:
        odds = [["2 or more lands in your opening hand", _odds(size, lands, 7, 2)],
                ["3 lands by your third turn", _odds(size, lands, 10, 3)],
                ["A ramp card by your third turn", _odds(size, counts["ramp"], 10, 1)]]
    if not cmdr["parts"]:
        notes.insert(0, "No commander yet: choose one so I can check colors and synergy.")
        problems = [p for p in problems if "color identity" not in p]
    return {"odds": odds, "total": total, "counts": counts, "curve": curve, "sources": sources, "pips": pips, "problems": problems,
            "notes": notes, "combos": combos[:5], "cards": sorted(rows, key=lambda r: (r["cmc"], r["name"]))}


def basics_for(commander: str, cards: dict, lands_target: int = 37) -> dict:
    """Basic lands to reach the land target (never past 100 cards), split by the colored pips in the deck."""
    a = analyze(commander, cards)
    if a.get("error"):
        return {"add": {}, "error": a["error"]}
    need = max(0, min(lands_target - a["counts"]["lands"], 100 - a["total"]))
    cols = list(a["pips"]) or []
    if not cols:
        return {"add": {"Wastes": need} if need else {}}
    weight = {k: a["pips"][k] + 1 for k in cols}
    add = {k: need * weight[k] // sum(weight.values()) for k in cols}
    for i in range(need - sum(add.values())):
        add[cols[i % len(cols)]] += 1
    return {"add": {BASICS[k]: v for k, v in add.items() if v}}


def deck_text(commander: str, cards: dict) -> str:
    """The list as the engine reads it."""
    full = {r[0]: r[1] for r in _db().execute("select name, layout from oracle where name like '% // %'")}
    line = lambda n: n.split(" // ")[0] if full.get(n) not in (None, "split") else n
    return "".join(f"{int(q)} {line(card(n)['name'])}\n" for n, q in cards.items()) + "".join(f"SB: 1 {line(card(n)['name'])}\n" for n in parts(commander))


def save(title: str, commander: str, cards: dict) -> dict:
    a = analyze(commander, cards)
    if a.get("error"):
        return {"ok": False, "errors": [a["error"]]}
    errors = list(a["problems"])
    if a["total"] != 100:
        errors.append(f"A Commander deck has exactly 100 cards including the commander; this has {a['total']}.")
    errors += [f"{n}: the game engine does not have this card" for n in parts(commander) + list(cards) if not playable(n)]
    if errors:
        return {"ok": False, "errors": errors[:15]}
    deck_id = "my_" + (_slug(title) or _slug(commander.replace(" + ", " ")))  # my_ prefix: never overwrites a bundled deck
    (BRIDGE / "decks" / f"{deck_id}.txt").write_text(deck_text(commander, cards), encoding="utf-8")
    return {"ok": True, "id": deck_id}
