"""Deck lists: parsing, validation against Commander rules, and online import."""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .abilities import coverage
from .cards import CardDB, CardDef, card_db

DECK_DIR = Path(__file__).parent / "decklists"
BASICS = {"plains", "island", "swamp", "mountain", "forest", "wastes",
          "snow-covered plains", "snow-covered island", "snow-covered swamp",
          "snow-covered mountain", "snow-covered forest"}
UA = {"User-Agent": "HordeMTGEngine/0.1", "Accept": "application/json"}


@dataclass
class Deck:
    name: str
    commanders: list
    cards: list
    strategy: str = ""
    archetype: str = "midrange"
    source: str = ""
    missing: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    play_tips: list = field(default_factory=list)

    @property
    def identity(self) -> set:
        s = set()
        for c in self.commanders:
            s |= set(c.color_identity)
        return s

    def colors_str(self) -> str:
        return "".join(c for c in "WUBRG" if c in self.identity) or "C"


LINE = re.compile(r"^\s*(\d+)\s*x?\s+(.+?)\s*(?:\([A-Za-z0-9]{2,6}\)\s*\S*)?\s*(?:\*[A-Za-z]+\*)?\s*$")


def parse_text(text: str):
    """Returns (meta, commander_names, [(count, name)])."""
    meta: dict = {}
    commanders: list = []
    main: list = []
    section = "main"
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^#\s*(name|archetype|strategy|tip|source)\s*:\s*(.*)$", line, re.I)
        if m:
            k = m.group(1).lower()
            if k == "tip":
                meta.setdefault("tips", []).append(m.group(2).strip())
            else:
                meta[k] = m.group(2).strip()
            continue
        if line.startswith(("#", "//")):
            continue
        low = line.lower().rstrip(":")
        if low in ("commander", "commanders"):
            section = "commander"
            continue
        if low in ("deck", "main", "mainboard", "maindeck"):
            section = "main"
            continue
        if low in ("sideboard", "maybeboard", "considering"):
            section = "skip"
            continue
        if low.startswith("commander:"):
            commanders.append(line.split(":", 1)[1].strip())
            continue
        if section == "skip":
            continue
        m = LINE.match(line)
        cnt, name = (int(m.group(1)), m.group(2)) if m else (1, line)
        name = re.sub(r"\s*\([A-Za-z0-9]{2,6}\)\s*\S*$", "", name).strip()
        if section == "commander":
            commanders.append(name)
        else:
            main.append((cnt, name))
    return meta, commanders, main


def build_deck(text: str, db: Optional[CardDB] = None, source: str = "") -> Deck:
    db = db or card_db()
    meta, cmd_names, main = parse_text(text)
    commanders, cards, missing = [], [], []
    for n in cmd_names:
        d = db.get(n)
        (commanders if d else missing).append(d or n)
    for cnt, n in main:
        d = db.get(n)
        if d is None:
            missing.append(n)
            continue
        cards.extend([d] * cnt)
    deck = Deck(meta.get("name", "Unnamed deck"), commanders, cards, meta.get("strategy", ""),
                meta.get("archetype", "midrange"), source or meta.get("source", ""), missing,
                play_tips=meta.get("tips", []))
    deck.issues = validate(deck)
    return deck


def load_deck(path, db=None) -> Deck:
    p = Path(path)
    if not p.exists():
        p = DECK_DIR / (str(path) if str(path).endswith(".txt") else f"{path}.txt")
    return build_deck(p.read_text(encoding="utf-8"), db, str(p.name))


def list_decks() -> list:
    return sorted(DECK_DIR.glob("*.txt"))


def validate(deck: Deck) -> list:
    """Commander format legality (CR 903.5 and the format's deck-construction rules)."""
    issues = []
    if deck.missing:
        issues.append(f"Unknown cards: {', '.join(map(str, deck.missing))}")
    if not deck.commanders:
        issues.append("No commander chosen.")
    for c in deck.commanders:
        if not c.can_be_commander:
            issues.append(f"{c.name} can't be a commander.")
    total = len(deck.cards) + len(deck.commanders)
    if total != 100:
        issues.append(f"Deck has {total} cards (needs exactly 100 including the commander).")
    ident = deck.identity
    seen: dict = {}
    for c in deck.cards:
        seen[c.name] = seen.get(c.name, 0) + 1
        if c.commander_legal != "legal":
            issues.append(f"{c.name} is {c.commander_legal.replace('_', ' ')} in Commander.")
        if not set(c.color_identity) <= ident:
            issues.append(f"{c.name} (identity {c.color_identity}) is outside the commander's identity.")
    for n, k in seen.items():
        if k > 1 and n.lower() not in BASICS and "any number of cards named" not in \
                next(c for c in deck.cards if c.name == n).text.lower():
            issues.append(f"{k} copies of {n} (singleton format).")
    return sorted(set(issues))


def deck_report(deck: Deck) -> dict:
    """How much of this deck's text the engine understands."""
    full = part = 0
    weak = []
    for c in sorted(set(deck.cards + deck.commanders), key=lambda c: c.name):
        u, t = coverage(c)
        if u == t:
            full += 1
        else:
            part += 1
            weak.append((c.name, f"{u}/{t}"))
    return {"fully_implemented": full, "partial": part, "partial_cards": weak}


# ------------------------------------------------------------------ online import
http_get = None     # replaces urllib where its HTTPS does not work (Android): url -> bytes, or None for "not found"


def _get_json(url: str, retries: int = 4):
    import time
    import urllib.error
    if http_get:
        data = http_get(url)
        if data is None:
            raise OSError("not found: " + url)
        return json.loads(data)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(4 * (attempt + 1))      # be polite: back off when rate limited
                continue
            raise


def fetch_archidekt(url_or_id: str, db=None) -> Deck:
    """Import a public Archidekt deck (https://archidekt.com/decks/<id>/...)."""
    m = re.search(r"decks/(\d+)", url_or_id) or re.fullmatch(r"(\d+)", url_or_id.strip())
    if not m:
        raise ValueError("Couldn't find an Archidekt deck id in that link.")
    data = _get_json(f"https://archidekt.com/api/decks/{m.group(1)}/")
    lines = ["# name: " + data.get("name", "Archidekt deck"), "Commander:"]
    main = []
    for c in data.get("cards", []):
        cats = [x.lower() for x in c.get("categories", [])]
        name = c["card"]["oracleCard"]["name"]
        if "sideboard" in cats or "maybeboard" in cats:
            continue
        if "commander" in cats:
            lines.append(name)
        else:
            main.append(f"{c.get('quantity', 1)} {name}")
    lines.append("Deck:")
    lines += main
    deck = build_deck("\n".join(lines), db, source=f"archidekt:{m.group(1)}")
    deck.strategy = deck.strategy or "Imported deck - no strategy notes."
    return deck


def search_archidekt(commander: str, limit: int = 8) -> list:
    """Most-viewed public Commander decks mentioning a commander: [(id, name, views, size)]."""
    from urllib.parse import quote
    url = (f"https://archidekt.com/api/decks/v3/?name={quote(commander)}&orderBy=-viewCount"
           f"&pageSize={limit}&deckFormat=3")
    return [(r["id"], r["name"], r.get("viewCount", 0), r.get("size", 0))
            for r in _get_json(url).get("results", [])][:limit]


def deck_to_text(deck: Deck, meta: dict) -> str:
    """Serialise a deck back to the bundled .txt format."""
    from collections import Counter
    out = []
    for k in ("name", "archetype", "source"):
        if meta.get(k):
            out.append(f"# {k}: {meta[k]}")
    if meta.get("strategy"):
        out.append(f"# strategy: {meta['strategy']}")
    for t in meta.get("tips", []):
        out.append(f"# tip: {t}")
    out.append("Commander:")
    out += [c.name for c in deck.commanders]
    out.append("Deck:")
    for name, n in sorted(Counter(c.name for c in deck.cards).items()):
        out.append(f"{n} {name}")
    return chr(10).join(out) + chr(10)
