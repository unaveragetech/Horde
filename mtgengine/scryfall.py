"""Build the engine's rules-grade card table from Scryfall's Oracle bulk data.

The Horde catalog (mtg_cards.db) has names/types/oracle text but no mana cost,
power/toughness, colors or legality - all of which a rules engine needs.  This
module downloads Scryfall's ``oracle_cards`` bulk file once (about 25 MB gz) and
stores one row per Oracle card in ``mtgengine/data/oracle.db``.  Pure stdlib so it
ports to Android unchanged.
"""
from __future__ import annotations

import gzip
import io
import json
import sqlite3
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
DB_PATH = DATA_DIR / "oracle.db"
UA = {"User-Agent": "HordeMTGEngine/0.1", "Accept": "application/json"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS oracle (
  name TEXT PRIMARY KEY, mana_cost TEXT, cmc REAL, type_line TEXT, oracle_text TEXT,
  power TEXT, toughness TEXT, loyalty TEXT, colors TEXT, color_identity TEXT,
  keywords TEXT, layout TEXT, commander_legal TEXT, can_be_commander INTEGER,
  faces TEXT, scryfall_id TEXT, oracle_id TEXT
);
CREATE TABLE IF NOT EXISTS rulings (oracle_id TEXT, published TEXT, comment TEXT);
CREATE INDEX IF NOT EXISTS rulings_o ON rulings(oracle_id);
CREATE TABLE IF NOT EXISTS cr (rule TEXT PRIMARY KEY, text TEXT);
CREATE INDEX IF NOT EXISTS oracle_lname ON oracle(name COLLATE NOCASE);
"""


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def _row(c: dict):
    faces = c.get("card_faces") or []
    f0 = faces[0] if faces else {}
    def pick(k):
        return c.get(k) if c.get(k) is not None else f0.get(k)
    text = c.get("oracle_text")
    if text is None and faces:
        text = "\n//\n".join(f.get("oracle_text", "") for f in faces)
    type_line = c.get("type_line") or f0.get("type_line", "")
    legal = (c.get("legalities") or {}).get("commander", "not_legal")
    front_type = type_line.split("//")[0]
    text_l = (text or "").lower()
    can_cmd = int(("legendary" in front_type.lower() and "creature" in front_type.lower())
                  or "can be your commander" in text_l)
    slim_faces = [{k: f.get(k) for k in ("name", "mana_cost", "type_line", "oracle_text",
                                         "power", "toughness", "loyalty", "colors")} for f in faces]
    return (
        c["name"], pick("mana_cost") or "", c.get("cmc", 0), type_line, text or "",
        pick("power"), pick("toughness"), pick("loyalty"),
        "".join(c.get("colors") or f0.get("colors") or []),
        "".join(c.get("color_identity") or []),
        ",".join(c.get("keywords") or []), c.get("layout", "normal"), legal, can_cmd,
        json.dumps(slim_faces) if slim_faces else "", c.get("id"), c.get("oracle_id"),
    )


def _load_rulings(db, log):
    """Wizards' official card rulings (via Scryfall) - used for interaction tests and tutor explanations."""
    meta = json.loads(_get("https://api.scryfall.com/bulk-data"))["data"]
    e = next(d for d in meta if d["type"] == "rulings")
    raw = gzip.decompress(_get(e["jsonl_download_uri"]))
    n = 0
    for line in io.BytesIO(raw):
        if line.strip():
            r = json.loads(line)
            if r.get("source", "wotc") == "wotc":
                db.execute("INSERT INTO rulings VALUES (?,?,?)", (r["oracle_id"], r["published_at"], r["comment"]))
                n += 1
    log(f"loaded {n} rulings")


CR_URL = "https://media.wizards.com/2026/downloads/MagicCompRules%2020261106.txt"


def _load_cr(db, log):
    """Comprehensive Rules, one row per numbered rule (e.g. '702.19b')."""
    import re
    try:
        txt = _get(CR_URL).decode("utf-8-sig", "replace")
    except Exception as ex:
        log(f"could not fetch Comprehensive Rules: {ex}")
        return
    body = txt.split("Glossary")[-2] if txt.count("Glossary") >= 2 else txt
    n = 0
    for m in re.finditer(r"^(\d{3}\.\d+[a-z]?)\.? (.+)$", txt, re.M):
        db.execute("INSERT OR REPLACE INTO cr VALUES (?,?)", (m.group(1), m.group(2).strip()))
        n += 1
    log(f"loaded {n} rules")


def sync(force: bool = False, log=print) -> Path:
    """Download + index Scryfall Oracle cards.  Skips if already built."""
    DATA_DIR.mkdir(exist_ok=True)
    if DB_PATH.exists() and not force:
        return DB_PATH
    meta = json.loads(_get("https://api.scryfall.com/bulk-data"))["data"]
    entry = next(d for d in meta if d["type"] == "oracle_cards")
    log(f"downloading {entry['jsonl_download_uri']} ({entry['compressed_size']//1_000_000} MB)")
    raw = gzip.decompress(_get(entry["jsonl_download_uri"]))
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    n = 0
    for line in io.BytesIO(raw):
        line = line.strip()
        if not line:
            continue
        c = json.loads(line)
        if c.get("layout") in ("token", "emblem", "art_series", "double_faced_token"):
            continue
        db.execute("INSERT OR REPLACE INTO oracle VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", _row(c))
        n += 1
    _load_rulings(db, log)
    _load_cr(db, log)
    db.commit()
    db.close()
    tmp.replace(DB_PATH)
    log(f"indexed {n} oracle cards -> {DB_PATH}")
    return DB_PATH


if __name__ == "__main__":
    import sys
    sync(force="--force" in sys.argv)
