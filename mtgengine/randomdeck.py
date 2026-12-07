"""Random legal Commander decks - used for fuzzing the engine and quick-play."""
from __future__ import annotations

from .cards import card_db
from .decks import Deck

BASIC_FOR = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}


def random_deck(rng, db=None, n_colors=None) -> Deck:
    db = db or card_db()
    rows = db.db.execute("SELECT name, color_identity FROM oracle WHERE can_be_commander=1 AND commander_legal='legal' "
                         "AND type_line LIKE 'Legendary Creature%'").fetchall()
    rows = [r for r in rows if len(r["color_identity"]) in ((n_colors,) if n_colors else (1, 2))]
    cr = rng.choice(rows)
    cmd = db.get(cr["name"])
    ident = set(cmd.color_identity)
    pool = db.db.execute("SELECT name, color_identity, type_line FROM oracle WHERE commander_legal='legal' "
                         "AND type_line NOT LIKE '%Land%' AND layout='normal'").fetchall()
    pool = [r for r in pool if set(r["color_identity"]) <= ident and r["name"] != cmd.name]
    rng.shuffle(pool)
    cards = [db.get(r["name"]) for r in pool[:62]]
    cards = [c for c in cards if c]
    land_n = 99 - len(cards)
    basics = [db.get(BASIC_FOR[c]) for c in sorted(ident)] or [db.get("Wastes")]
    for i in range(land_n):
        cards.append(basics[i % len(basics)])
    return Deck(f"Random {cmd.name}", [cmd], cards, "random", "random")
