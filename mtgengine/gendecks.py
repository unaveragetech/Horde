"""Generate extra Commander decks from data/oracle.db.  python -m mtgengine.gendecks
Each deck: a real legendary commander, 99 legal on-identity cards leaning on the commander's creature type /
keywords, a creature-heavy curve with ramp-less basics, written as bridge/decks/<slug>.txt (SB: commander)."""
import random, re, sqlite3
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE.parent / "bridge" / "decks"
COMMANDERS = [
    "Atraxa, Praetors' Voice", "Edgar Markov", "Meren of Clan Nel Toth", "Zada, Hedron Grinder",
    "Karador, Ghost Chieftain", "Lathril, Blade of the Elves", "Isshin, Two Heavens as One", "Najeela, the Blade-Blossom",
    "Kykar, Wind's Fury", "Sliver Overlord", "Marwyn, the Nurturer", "Mizzix of the Izmagnus",
    "Yarok, the Desecrated", "Korvold, Fae-Cursed King", "Ur-Dragon", "The Ur-Dragon",
    "Prossh, Skyraider of Kher", "Animar, Soul of Elements", "Olivia Voldaren", "Tymna the Weaver",
    "Gishath, Sun's Avatar", "Miirym, Sentinel Wyrm", "Narset, Enlightened Exile", "Chulane, Teller of Tales",
]

def main():
    random.seed(7)
    db = sqlite3.connect(HERE / "data" / "oracle.db")
    db.row_factory = sqlite3.Row
    rows = [r for r in db.execute("select * from oracle where commander_legal='legal' and layout='normal'")]
    made = 0
    for cn in COMMANDERS:
        c = next((r for r in rows if r["name"] == cn and r["can_be_commander"]), None)
        if not c:
            continue
        ident = set(c["color_identity"] or "")
        subs = set(re.findall(r"[A-Z][a-z]+", (c["type_line"] or "").split("—")[-1])) if "—" in (c["type_line"] or "") else set()
        kws = set(k.strip() for k in (c["keywords"] or "").split(",") if k.strip())
        def ok(r):
            ci = set(r["color_identity"] or "")
            return ci <= ident and r["name"] != cn and "Land" not in r["type_line"] and "Basic" not in r["type_line"] \
                and "Legendary" not in r["type_line"] or (ci <= ident and "Legendary" in r["type_line"] and False)
        pool = [r for r in rows if ok(r) and (r["cmc"] or 0) <= 7]
        def score(r):
            s = random.random()
            t = (r["type_line"] or "") + " " + (r["oracle_text"] or "")
            if any(x in t for x in subs): s += 2
            if any(k in (r["keywords"] or "") for k in kws): s += 1
            if "Creature" in (r["type_line"] or ""): s += 0.6
            if (r["cmc"] or 0) <= 4: s += 0.4
            if re.search(r"Aura|Equipment|Saga|Vehicle", r["type_line"] or ""): s -= 0.5
            return s
        pool.sort(key=score, reverse=True)
        picks = [r["name"] for r in pool[:62]]
        lands = [r for r in rows if "Land" in r["type_line"] and "Basic" not in r["type_line"] and set(r["color_identity"] or "") <= ident and "{T}" in (r["oracle_text"] or "") and "enters tapped" not in (r["oracle_text"] or "")]
        random.shuffle(lands)
        nonbasic = [r["name"] for r in lands[:6]]
        basics = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
        cols = [basics[x] for x in "WUBRG" if x in ident] or ["Wastes"]
        need = 99 - len(picks) - len(nonbasic)
        lines = {}
        for n in picks + nonbasic: lines[n] = 1
        for i in range(need): lines[cols[i % len(cols)]] = lines.get(cols[i % len(cols)], 0) + 1
        slug = re.sub(r"[^a-z]+", "_", cn.lower().split(",")[0].replace("the ", "")).strip("_")
        text = "\n".join(f"{q} {n}" for n, q in lines.items()) + f"\nSB: 1 {cn}\n"
        (OUT / f"{slug}.txt").write_text(text, encoding="utf-8")
        made += 1
        print(slug, sum(lines.values()))
    print("made", made)

if __name__ == "__main__":
    main()
