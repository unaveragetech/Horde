"""Guided Commander deck building: composition targets, synergy tags, community reference decks, saving.

Reference decks are public community lists from Archidekt (fetched only when the player asks, then cached),
plus the curated lists in mtgengine/decklists that were pulled from there earlier.
"""
from __future__ import annotations

import functools
import json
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
    return f"{k.split(':')[1]}s are the bodies; cards that mention them reward each one." if k.startswith("tribe:") else THEMES[k][3]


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
    for did, name, views, _size in search_archidekt(short, 14):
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


def references(commander: str) -> dict:
    c = leader(commander)
    if not c:
        return {"error": "unknown commander", "decks": []}
    f = CACHE / f"{_slug(c['name'])}.json"
    error = ""
    with _fetch_lock:
        if f.exists():
            found = json.loads(f.read_text(encoding="utf-8"))
        else:
            try:
                found = _archidekt(c["name"])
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
                         "where commander_legal='legal' and layout in ('normal','modal_dfc','adventure') and cmc <= 5 order by cmc, name").fetchall()
    return tuple({"name": n, "cost": m or "", "cmc": v or 0, "type": t or "", "text": x or "", "ci": "".join(k for k in "WUBRG" if k in (ci or "")), "legal": lg}
                 for n, m, v, t, x, ci, lg in rows if playable(n) and "Basic" not in (t or ""))


def _legal_for(c: dict, cmdr: dict) -> bool:
    return c["legal"] == "legal" and set(c["ci"]) <= set(cmdr["ci"])


def _describe(c: dict, cmdr: dict, tribe: list[str], deck: list[dict], freq: dict, n: int) -> dict:
    t = tags(c, tribe)
    wanted = commander_themes(cmdr)
    why, partners = [], []
    titles = {k: title for k, title, *_ in CATEGORIES}
    for r in t["roles"]:
        why.append(f"Fills the “{titles[r]}” job.")
    for k, sides in t["themes"].items():
        match = [d["name"] for d in deck if d["name"] != c["name"] and k in d["_t"]["themes"]
                 and any(s != x for s in sides for x in d["_t"]["themes"][k])]
        if k in wanted:
            why.append(f"{'Feeds' if 'enabler' in sides else 'Pays off'} your commander's {theme_name(k)} theme. {theme_why(k)}")
        if match:
            partners.append({"theme": theme_name(k), "cards": match[:6], "why": theme_why(k)})
    if freq.get(c["name"]) and n:
        why.append(f"In {freq[c['name']]} of {n} community decks for this commander.")
    against = []
    if c["cmc"] >= 6:
        against.append("Expensive: it will often sit in your hand early.")
    if re.search(r"enters (the battlefield )?tapped", c["text"], re.I):
        against.append("Can enter tapped, which slows that turn down.")
    if not t["roles"] and not any(k in wanted for k in t["themes"]) and "Land" not in c["type"]:
        against.append("No clear job or link to your commander that I can detect. Ask what it is for.")
    return {**{k: c[k] for k in ("name", "cost", "cmc", "type", "text")}, "roles": t["roles"], "why": why,
            "against": against, "partners": partners, "uses": freq.get(c["name"], 0),
            "fit": sum(2 for k in t["themes"] if k in wanted)}


def _load(cards: dict, tribe: list[str]) -> list[dict]:
    out = []
    for name, q in cards.items():
        c = card(name)
        if c:
            c["_t"], c["qty"] = tags(c, tribe), int(q)
            out.append(c)
    return out


def suggest(commander: str, category: str, cards: dict, freq: list, n: int, q: str = "") -> dict:
    cmdr = leader(commander)
    if not cmdr:
        return {"cards": []}
    tribe = tribe_of(cmdr)
    deck = _load(cards, tribe)
    have = {d["name"] for d in deck} | {c["name"] for c in cmdr["parts"]}
    f = dict(freq or [])
    wanted = set(commander_themes(cmdr))

    def fits(c):
        t = tags(c, tribe)
        if category == "synergy":
            return "Land" not in c["type"] and bool(wanted & set(t["themes"])) and not t["roles"]
        if category == "other":
            return "Land" not in c["type"] and not t["roles"] and not wanted & set(t["themes"])
        return category in t["roles"]

    pool = {}
    if q.strip():
        for (name,) in _db().execute("select name from oracle where name like ? or oracle_text like ? or type_line like ? limit 300", (f"%{q.strip()}%",) * 3):
            pool[name] = card(name)
    else:
        for name in f:
            c = card(name)
            if c and fits(c):
                pool[c["name"]] = c
        if len(pool) < 24:  # top up from the whole card database: on-color, cheap first
            for c in _all_cards():
                if c["name"] not in pool and _legal_for(c, cmdr) and fits(c):
                    pool[c["name"]] = c
                    if len(pool) >= 80:
                        break
    items = [_describe(c, cmdr, tribe, deck, f, n) for c in pool.values() if c and c["name"] not in have and _legal_for(c, cmdr) and playable(c["name"])]
    items.sort(key=lambda x: (-x["uses"], -x["fit"], x["cmc"], x["name"]))
    return {"cards": items[:24]}


def analyze(commander: str, cards: dict, freq: list = (), n: int = 0) -> dict:
    cmdr = leader(commander)
    if not cmdr:
        return {"error": "unknown commander"}
    tribe = tribe_of(cmdr)
    deck = _load(cards, tribe)
    counts = {k: 0 for k, *_ in CATEGORIES}
    curve, sources, pips = [0] * 8, {k: 0 for k in cmdr["ci"]}, {k: 0 for k in cmdr["ci"]}
    themes: dict[str, dict] = {}
    problems, rows = [f"{n}: not found in the card database" for n in cards if not card(n)], []
    wanted = set(commander_themes(cmdr))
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
        rows.append({"name": d["name"], "qty": q, "cmc": d["cmc"], "type": d["type"], "roles": t["roles"]})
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
    return {"total": total, "counts": counts, "curve": curve, "sources": sources, "pips": pips, "problems": problems,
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
    full = {r[0]: r[1] for r in _db().execute("select name, layout from oracle where name like '% // %'")}
    line = lambda n: n.split(" // ")[0] if full.get(n) not in (None, "split") else n
    text = "".join(f"{int(q)} {line(card(n)['name'])}\n" for n, q in cards.items()) + "".join(f"SB: 1 {line(card(n)['name'])}\n" for n in parts(commander))
    (BRIDGE / "decks" / f"{deck_id}.txt").write_text(text, encoding="utf-8")
    return {"ok": True, "id": deck_id}
