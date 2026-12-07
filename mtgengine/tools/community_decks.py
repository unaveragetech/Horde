"""Replace the auto-generated opponent decks with real public Archidekt Commander lists.

Only a list that is 100 cards, legal, inside color identity and fully supported by the engine is used;
otherwise the existing file is left alone.  Run:  python -m mtgengine.tools.community_decks
"""
from __future__ import annotations

import json
import re
import sys

from .. import deckbuild as b
from ..gendecks import COMMANDERS
from ..xmbridge import BRIDGE


def main(only=None):
    decks_dir = BRIDGE / "decks"
    src_file = decks_dir / "sources.json"
    sources = json.loads(src_file.read_text(encoding="utf-8")) if src_file.exists() else {}
    for commander in COMMANDERS:
        c = b.card(commander)
        if only and commander not in only or not c or c["name"] != commander:
            continue
        slug = re.sub(r"[^a-z]+", "_", commander.lower().split(",")[0].replace("the ", "")).strip("_")
        if not (decks_dir / f"{slug}.txt").exists():
            continue
        try:
            found = b._archidekt(commander, want=8)
        except Exception as e:
            print(slug, "lookup failed:", e)
            continue
        for d in found:  # most viewed first
            cards = {}
            for name, q in d["cards"].items():
                k = b.card(name)
                cards[k["name"] if k else name] = q
            lead = sorted(d["commanders"], key=lambda n: n != commander)  # keep this deck's namesake first
            spec = " + ".join(lead)
            if not b.leader(spec):
                continue
            a = b.analyze(spec, cards)
            if a["total"] != 100 or a["problems"] or len(a["cards"]) != len(cards) or a["counts"]["lands"] < 28 \
                    or not all(b.playable(n) for n in cards):
                continue
            saved = b.save(slug, spec, cards)
            if not saved["ok"]:
                continue
            (decks_dir / f"{saved['id']}.txt").replace(decks_dir / f"{slug}.txt")
            sources[slug] = {"name": d["name"], "url": d["url"], "views": d["views"]}
            src_file.write_text(json.dumps(sources, indent=1), encoding="utf-8")
            print(slug, "->", d["url"], d["views"], flush=True)
            break
        else:
            print(slug, f"kept: none of {len(found)} community lists passed the checks", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
