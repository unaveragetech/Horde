"""Download real community Commander decks (Archidekt) for the bundled opponents.

For each commander we look at the most-viewed public lists, keep those that are legal
100-card Commander decks, and pick the one whose cards the engine understands best.
Run:  python -m mtgengine.tools.fetch_decks
"""
from __future__ import annotations

import sys
import time

from ..decks import (DECK_DIR, build_deck, deck_report, deck_to_text, fetch_archidekt, search_archidekt)
from ..abilities import coverage

# commander -> (file slug, archetype, strategy notes, tips)
PLAN = {
    "Krenko, Tin Street Kingpin": ("krenko_goblins", "aggro",
        "Mono-red Goblin aggro. Cast cheap Goblins early, then get Krenko attacking: each attack puts a +1/+1 counter "
        "on him and makes Goblin tokens equal to his power, so the army snowballs. Haste and pump spells turn the "
        "tokens into lethal swings; burn clears blockers.",
        ["Attack with Krenko every turn he can survive; the counter happens before the tokens, so he makes more each time.",
         "Burn the smallest blockers that could trade with Krenko.",
         "Weak to sweepers: don't overcommit if an opponent is holding up 4+ mana in white or black."]),
    "Ghalta, Primal Hunger": ("ghalta_stompy", "ramp",
        "Mono-green ramp into huge creatures. Accelerate with mana dorks and land-fetching spells, drop Ghalta (or other "
        "fatties) a turn or two early, and trample over. Fight/bite spells and Beast Within handle problem permanents.",
        ["Prioritise mana development on turns 1-3; a turn-3 four-drop is how this deck wins.",
         "Keep lands in hand if you can't use mana, but never skip a land drop.",
         "Trample means chump blocks barely help opponents - count lethal carefully."]),
    "Brimaz, King of Oreskos": ("brimaz_tokens", "tokens",
        "Mono-white tokens and go-wide. Fill the board with small creatures, make them huge with anthem effects, and "
        "attack with Brimaz, who creates a vigilant attacking Cat token every attack. Wraths are your enemy; hold some "
        "threats back when an opponent has lots of mana up.",
        ["Anthem effects (+1/+1 to your creatures) are your best cards - cast them before attacking.",
         "Brimaz has vigilance, so he attacks AND stays back as a blocker (and makes a blocking token).",
         "Hold a few creatures in hand against sweepers when you already have a big board."]),
    "Talrand, Sky Summoner": ("talrand_spells", "control",
        "Mono-blue spellslinger control. Counter what matters, draw cards, and every instant or sorcery you cast makes a "
        "2/2 flying Drake via Talrand. Keep mana up on opponents' turns for counterspells; win in the air with Drakes.",
        ["Don't tap out on your own turn if you hold a counterspell - make opponents act into your open mana.",
         "Cast cheap instants during the end step of the opponent to draw cards and make Drakes at no tempo cost.",
         "Counter threats and sweepers, not every spell: save counters for what would actually beat you."]),
}


def main(only=None):
    DECK_DIR.mkdir(exist_ok=True)
    for cmdr, (slug, arch, strat, tips) in PLAN.items():
        if only and slug not in only:
            continue
        print(f"== {cmdr}")
        best = None
        for did, name, views, size in search_archidekt(cmdr, 8):
            time.sleep(1.5)
            try:
                d = fetch_archidekt(str(did))
            except Exception as e:
                print("  skip", did, e)
                continue
            if d.issues or not d.commanders or d.commanders[0].name != cmdr:
                print(f"  {did} {name[:35]:35} views={views} issues={len(d.issues)} {d.issues[:1]}")
                continue
            rep = deck_report(d)
            cover = rep["fully_implemented"] / max(1, rep["fully_implemented"] + rep["partial"])
            print(f"  {did} {name[:35]:35} views={views} coverage={cover:.0%}")
            if best is None or cover > best[0]:
                best = (cover, did, name, d)
        if not best:
            print("  no legal deck found")
            continue
        cover, did, name, deck = best
        meta = {"name": f"{cmdr.split(',')[0]} - {name}", "archetype": arch, "strategy": strat, "tips": tips,
                "source": f"https://archidekt.com/decks/{did}"}
        (DECK_DIR / f"{slug}.txt").write_text(deck_to_text(deck, meta), encoding="utf-8")
        print(f"  -> saved {slug}.txt ({cover:.0%} engine coverage)")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
