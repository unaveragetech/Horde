"""Deck research for the web table: full card lists, role analysis, legality and play notes."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .xmbridge import BRIDGE
from .xmtutor import _db

HAND_BUILT = {"brimaz_tokens", "ghalta_stompy", "krenko_goblins", "talrand_spells"}

# commander -> (plan, how to pilot it, how to beat it). Written for this project; advice, not rules.
NOTES = {
    "Brimaz, King of Oreskos": ("Go wide with Cat tokens and anthem effects.", "Cast Brimaz early and attack only when the board lets Brimaz survive; each attack or block makes another Cat. Add team pumps once you have bodies.", "Remove Brimaz before it attacks twice, or sweep the board."),
    "Ghalta, Primal Hunger": ("Huge creatures; Ghalta gets cheaper the more power you control.", "Ramp, deploy big creatures, then cast Ghalta for a fraction of its price. Total power, not creature count, matters.", "Sweepers and chump blockers; without a board Ghalta costs its full price."),
    "Krenko, Tin Street Kingpin": ("Goblin swarm that grows each time Krenko attacks.", "Protect Krenko and attack when it is safe; every attack grows Krenko and leaves more tokens behind.", "Kill or block Krenko; token sweepers."),
    "Talrand, Sky Summoner": ("Cast instants and sorceries; each makes a flying Drake.", "Hold mana up. Counter and draw on other players' turns so your spells also build an air force.", "Pressure early, force spells at bad times, answer Talrand."),
    "Atraxa, Praetors' Voice": ("Proliferate counters: +1/+1, loyalty, poison and more.", "Get counters onto things first, then let Atraxa grow them every end step.", "Remove Atraxa; exile counter engines."),
    "Edgar Markov": ("Vampire tribal that creates tokens from the command zone (eminence).", "Cast Vampires early: Edgar helps even while still in the command zone. Attack in numbers.", "Board wipes; the engine works even without Edgar on the battlefield."),
    "Meren of Clan Nel Toth": ("Recursion: creatures die, experience rises, creatures come back.", "Sacrifice or trade creatures with useful enter/leave effects and rebuy them at your end step.", "Exile the graveyard."),
    "Zada, Hedron Grinder": ("Target Zada with a single-target trick and every other creature gets a copy.", "Build several creatures first, then aim cheap tricks at Zada.", "Respond by removing Zada while the trick is on the stack."),
    "Karador, Ghost Chieftain": ("Fill the graveyard, then cast creatures from it.", "Trade freely; Karador gets cheaper and replays one creature each turn.", "Graveyard exile."),
    "Lathril, Blade of the Elves": ("Elf tribal that drains the table.", "Grow Elf count; Lathril's attacks make more, then its tap ability finishes.", "Sweepers; block Lathril."),
    "Isshin, Two Heavens as One": ("Attack triggers happen twice.", "Prioritize creatures with 'whenever this attacks' text and attack every safe turn.", "Remove Isshin; deter attacks."),
    "Najeela, the Blade-Blossom": ("Warrior swarm with extra combats.", "Build Warriors; with five colors available the extra combat can end games.", "Stop her early; fog effects."),
    "Kykar, Wind's Fury": ("Noncreature spells make Spirits that can be turned into mana.", "Chain cheap spells; convert Spirits to red mana for a big turn.", "Token sweepers; remove Kykar."),
    "Sliver Overlord": ("Slivers share abilities; the commander fetches whichever one you need.", "Search for the right Sliver for the situation, such as protection first.", "Wipe the board before the abilities stack up."),
    "Marwyn, the Nurturer": ("Elves grow Marwyn, which taps for that much mana.", "Deploy Elves after Marwyn so it grows; use the big mana for large plays.", "Removal on Marwyn."),
    "Mizzix of the Izmagnus": ("Experience counters make instants and sorceries cheaper.", "Cast spells in increasing mana value to climb experience.", "Remove Mizzix early."),
    "Yarok, the Desecrated": ("Enter-the-battlefield triggers happen twice.", "Play creatures and lands with enter effects once Yarok is down.", "Remove Yarok."),
    "Korvold, Fae-Cursed King": ("Sacrifice permanents to grow and draw.", "Feed Korvold treasures, tokens and spare lands.", "Instant removal when a sacrifice is on the stack."),
    "The Ur-Dragon": ("Dragons cost less even from the command zone; attacking draws cards.", "Ramp, cast Dragons, attack in flights.", "Pressure early while the hand is expensive."),
    "Prossh, Skyraider of Kher": ("Casting Prossh makes Kobold tokens equal to mana spent.", "Recasting with commander tax makes even more tokens; use sacrifice payoffs.", "Counter or sweep tokens."),
    "Animar, Soul of Elements": ("Creature spells get cheaper as Animar grows.", "Cast creature after creature; Animar has protection from white and black.", "Use red or green or colorless answers."),
    "Olivia Voldaren": ("Ping creatures, turn them into Vampires, steal them.", "Keep mana open and use her abilities at instant speed.", "Remove her; stolen creatures return when she leaves."),
    "Tymna the Weaver": ("Draw cards for the number of opponents you damaged.", "Spread small evasive attacks across several players.", "Block well; remove her."),
    "Gishath, Sun's Avatar": ("Dinosaurs: combat damage reveals more Dinosaurs for free.", "Ramp to Gishath and connect.", "Chump block; remove before combat."),
    "Miirym, Sentinel Wyrm": ("Each nontoken Dragon you cast brings a copy.", "Land Miirym first, then Dragons. Ward protects it.", "Pay the ward tax or sweep."),
    "Narset, Enlightened Exile": ("Attacks let you recast noncreature, nonland cards from graveyards.", "Stock graveyards with good spells and attack with Narset.", "Graveyard exile; block her."),
    "Chulane, Teller of Tales": ("Each creature spell draws a card and drops a land.", "Cheap creatures chain into more cards and mana; bounce to recast.", "Remove Chulane immediately."),
}

ROLES = [
    ("Ramp (extra mana)", lambda t, x: "Land" not in t and re.search(r"\{T\}[^.\n]*: Add|search your library for (a|up to \w+) (basic )?(land|Forest|Plains|Island|Swamp|Mountain)|put (a|that) land card[^.]*onto the battlefield", x, re.I)),
    ("Card draw", lambda t, x: re.search(r"draw (a|two|three|four|X|that many) cards?|draws? cards? equal", x, re.I)),
    ("Targeted removal", lambda t, x: re.search(r"(destroy|exile) target|deals? \w+ damage to (any target|target creature)|counter target", x, re.I)),
    ("Board wipes", lambda t, x: re.search(r"(destroy|exile) all|each creature gets -|deals? \w+ damage to each creature", x, re.I)),
    ("Token makers", lambda t, x: re.search(r"create [^.]*token", x, re.I)),
]


def _sources() -> dict:
    """Where community lists came from (written by mtgengine.tools.community_decks)."""
    f = BRIDGE / "decks" / "sources.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def parse_deck(deck_id: str):
    f: Path = BRIDGE / "decks" / f"{deck_id}.txt"
    if not re.fullmatch(r"[a-z0-9_]+", deck_id) or not f.exists():
        return None
    main, cmd = [], []
    for line in f.read_text(encoding="utf-8").splitlines():
        m = re.match(r"(SB:\s*)?(\d+)\s+(.+)", line.strip())
        if m:
            (cmd if m.group(1) else main).append((int(m.group(2)), m.group(3).strip()))
    return main, cmd


def lookup(c, name: str):
    q = "select name,mana_cost,cmc,type_line,oracle_text,color_identity,commander_legal,power,toughness from oracle where "
    return (c.execute(q + "name = ? collate nocase", (name,)).fetchone()
            or c.execute(q + "name like ? collate nocase limit 1", (name + " //%",)).fetchone())


def deck_detail(deck_id: str) -> dict:
    parsed = parse_deck(deck_id)
    if not parsed:
        return {"error": "unknown deck"}
    main, cmd = parsed
    c = _db()
    cards, curve, types, pipcount = [], [0] * 8, {}, {k: 0 for k in "WUBRG"}
    roles = {name: [] for name, _ in ROLES}
    problems, ident = [], set()
    rows = [(q, n, True) for q, n in cmd] + [(q, n, False) for q, n in main]
    for q, n, is_cmd in rows:
        r = lookup(c, n)
        if not r:
            problems.append(f"{n}: not found in the card database")
            continue
        name, cost, cmc, tline, text, ci, legal, power, tough = r
        tline, text, cost = tline or "", text or "", cost or ""
        if is_cmd:
            ident |= set(ci or "") & set("WUBRG")
        kind = next((k for k in ("Land", "Creature", "Planeswalker", "Instant", "Sorcery", "Artifact", "Enchantment", "Battle") if k in tline), "Other")
        types[kind] = types.get(kind, 0) + q
        if kind != "Land":
            curve[min(7, int(cmc or 0))] += q
            for k in "WUBRG":
                pipcount[k] += q * cost.count("{" + k + "}")
        for rn, test in ROLES:
            if test(tline, text):
                roles[rn].append(name)
        cards.append({"name": name, "qty": q, "cost": cost, "cmc": cmc or 0, "type": tline, "kind": kind, "text": text,
                      "ci": ci or "", "legal": legal, "pt": f"{power}/{tough}" if power is not None else "", "commander": is_cmd})
    total = sum(x["qty"] for x in cards)
    if total != 100:
        problems.append(f"{total} cards; a Commander deck has exactly 100 including the commander (CR 903.5a)")
    for x in cards:
        if x["legal"] == "banned":
            problems.append(f"{x['name']} is banned in Commander")
        elif x["legal"] == "not_legal":
            problems.append(f"{x['name']} is not legal in Commander")
        if set(x["ci"]) - ident - {",", " "}:
            problems.append(f"{x['name']} is outside the commander's color identity")
        if x["qty"] > 1 and "Basic" not in x["type"] and "any number of cards named" not in x["text"]:
            problems.append(f"{x['name']} appears {x['qty']} times (singleton rule, CR 903.5b)")
    commander = cmd[0][1] if cmd else ""
    pair = " + ".join(n for _, n in cmd)
    plan, pilot, beat = NOTES.get(commander, ("Built around its commander.", "Read the commander's text and play toward it.", "Answer the commander."))
    lands = types.get("Land", 0)
    nonland = max(1, sum(curve))
    avg = sum(x["cmc"] * x["qty"] for x in cards if x["kind"] != "Land") / nonland
    observations = [f"{lands} lands (typical Commander decks run about 36-38)." + (" Light on lands: mulligan one-landers." if lands < 33 else ""),
                    f"Average mana value of nonland cards: {avg:.1f}." + (" Expensive: prioritize ramp." if avg > 3.8 else "")]
    for rn, _ in ROLES[:4]:
        n = len(roles[rn])
        if n < (3 if rn == "Board wipes" else 8):
            observations.append(f"Only {n} cards found for {rn.lower()}: a weak spot.")
    return {"id": deck_id, "commander": pair, "identity": "".join(k for k in "WUBRG" if k in ident), "total": total,
            "handBuilt": deck_id in HAND_BUILT, "source": _sources().get(deck_id), "plan": plan, "pilot": pilot, "beat": beat, "cards": cards, "curve": curve,
            "types": types, "pips": pipcount, "roles": roles, "observations": observations, "problems": problems}


def search_cards(q: str, limit: int = 40) -> list[dict]:
    """Every word must appear in the name, type line or rules text."""
    words = [w for w in q.split() if w][:6]
    if not words:
        return []
    cond = " and ".join("(name like ? or type_line like ? or oracle_text like ?)" for _ in words)
    args = [f"%{w}%" for w in words for _ in range(3)]
    rows = _db().execute(f"select name,mana_cost,type_line,oracle_text,commander_legal from oracle where {cond} "
                         "order by (name like ?) desc, name limit ?", args + [q.strip() + "%", limit]).fetchall()
    return [{"name": n, "cost": c or "", "type": t or "", "text": x or "", "legal": l} for n, c, t, x, l in rows]
