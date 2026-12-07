"""Index an XMage checkout: which ability/effect classes each card uses, keyed by Oracle clause.

XMage (MIT) writes the Oracle clause as a comment above the Java that implements it. Pairing the two
tells us, for every clause shape the template parser can't read, which *rules primitive* it is
(e.g. TransformSourceEffect, BushidoAbility) - the work list for new engine ops.

    python -m mtgengine.tools.xmage_index <path-to-mage-checkout> [--out mtgengine/data/xmage_index.json]
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

CLASS_RE = re.compile(r"new\s+([A-Z][A-Za-z0-9_]*)\s*\(")
SKIP = {"CardType", "MageInt", "UUID", "ArrayList", "HashMap", "FilterCreaturePermanent", "StaticFilters",
        "ManaCostsImpl", "TargetPlayer"}


def index(root: Path) -> dict:
    cards = {}
    cls_count = collections.Counter()
    cls_clause = collections.defaultdict(collections.Counter)
    for f in (root / "Mage.Sets" / "src" / "mage" / "cards").rglob("*.java"):
        txt = f.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'super\(\s*ownerId\s*,\s*setInfo\s*,[^;]*?"([^"]*)"\s*\)\s*;', txt)
        name = None
        mm = re.search(r"public final class (\w+) extends", txt)
        if not mm:
            continue
        used = set()
        blocks = re.split(r"\n\s*//\s*", txt)
        entries = []
        for b in blocks[1:]:
            clause, _, code = b.partition("\n")
            code = re.split(r"\n\s*//|\n\s*\}", code)[0]
            cl = set(c for c in CLASS_RE.findall(code) if c not in SKIP)
            if not cl or len(clause) < 6:
                continue
            entries.append((clause.strip(), sorted(cl)))
            for c in cl:
                used.add(c)
                cls_clause[c][clause.strip()[:90]] += 1
        for c in used:
            cls_count[c] += 1
        cards[mm.group(1)] = {"classes": sorted(used), "clauses": entries}
    return {"cards": cards, "class_count": cls_count.most_common(),
            "class_samples": {c: [s for s, _ in cls_clause[c].most_common(3)] for c, _ in cls_count.most_common(400)}}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path(__file__).resolve().parent.parent / "data" / "xmage_index.json"
    d = index(root)
    out.write_text(json.dumps(d), encoding="utf-8")
    print(f"{len(d['cards'])} cards, {len(d['class_count'])} distinct classes -> {out}")
    for c, n in d["class_count"][:40]:
        print(f"{n:6} {c:45} e.g. {d['class_samples'].get(c, [''])[0][:70]}")
