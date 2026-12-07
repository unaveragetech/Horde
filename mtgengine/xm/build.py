"""Translate every Commander-legal card we can from an XMage checkout.

    python -m mtgengine.xm.build [<mage checkout>]

Writes mtgengine/data/xm_overlay.pkl (translated abilities) and xm_reasons.json (why the rest could not be
translated, ranked) - that ranking is the exact list of XMage classes still to port.
"""
from __future__ import annotations

import collections
import json
import pickle
import re
import sys
from pathlib import Path

from ..cards import card_db
from . import translate as T
from .overlay import PATH


def main(root=None):
    root = Path(root) if root else T.XMAGE_ROOT
    files = {}
    for f in (root / "Mage.Sets" / "src" / "mage" / "cards").rglob("*.java"):
        files[f.stem.lower()] = f
    db = card_db()
    out, reasons = {}, collections.Counter()
    n = 0
    for (name,) in db.db.execute("SELECT name FROM oracle WHERE commander_legal='legal'"):
        f = files.get(re.sub(r"[^a-z0-9]", "", name.lower()))
        if f is None:
            continue
        n += 1
        d = db.get(name)
        try:
            out[name] = T.translate_file(f, d)
        except T.Unsupported as e:
            reasons[str(e)[:90]] += 1
        except Exception as e:                       # a translator bug must never break the build
            reasons["BUG " + type(e).__name__ + ": " + str(e)[:60]] += 1
    PATH.write_bytes(pickle.dumps(out))
    (PATH.parent / "xm_reasons.json").write_text(json.dumps(reasons.most_common(400), indent=0), encoding="utf-8")
    print(f"{len(out)}/{n} cards translated from XMage classes; top reasons:")
    for r, c in reasons.most_common(25):
        print(f"{c:6} {r}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
