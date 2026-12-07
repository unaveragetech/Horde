"""Rank the unsupported rules-text clauses across the whole Commander card pool.

    python -m mtgengine.tools.coverage [top_n] [--kind effect|trigger|static]

For each normalised clause: how many cards contain it, and how many cards it is the *only*
blocker for (fixing it alone makes the card fully supported).
"""
from __future__ import annotations

import collections
import re
import sys

from .. import abilities as A
from ..cards import card_db


def norm(t: str) -> str:
    t = t.lower().strip().rstrip(".")
    t = re.sub(r"\{[^}]+\}", "{m}", t)
    t = re.sub(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", "N", t)
    return t[:110]


def run(top=60, kind=None, quiet=False):
    db = card_db()
    A.FAIL_LOG = []
    per_card = {}
    total = full = 0
    for r in db.db.execute("SELECT name FROM oracle WHERE commander_legal='legal'"):
        d = db.get(r[0])
        before = len(A.FAIL_LOG)
        d.abilities
        fails = {(k, norm(t)) for _, k, t in A.FAIL_LOG[before:]}
        # keyword-only incompleteness (partner, kicker...) counts too
        incomplete_kw = any(a.kind == "keyword" and not a.complete for a in d.abilities)
        total += 1
        if not fails and not incomplete_kw:
            full += 1
        per_card[d.name] = (fails, incomplete_kw)
    cnt, solo, ex = collections.Counter(), collections.Counter(), {}
    for name, (fails, kw) in per_card.items():
        for f in fails:
            cnt[f] += 1
            ex.setdefault(f, name)
            if len(fails) == 1 and not kw:
                solo[f] += 1
    A.FAIL_LOG = None
    from ..xm.overlay import lookup
    via_xm = sum(1 for n, (f, kw) in per_card.items() if (f or kw) and lookup(n))
    if not quiet:
        print(f"{full}/{total} commander-legal cards fully parsed by the template parser ({full/total:.1%});"
              f" +{via_xm} from the XMage class translation = {(full + via_xm)/total:.1%}")
        for (k, t), n in sorted(cnt.items(), key=lambda x: -(x[1] + 3 * solo[x[0]])):
            if kind and k != kind:
                continue
            print(f"{n:5} cards ({solo[(k, t)]:4} solo) [{k[:4]}] {t}   e.g. {ex[(k, t)]}")
            top -= 1
            if top <= 0:
                break
    return full, total, cnt, solo, per_card


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    kind = sys.argv[sys.argv.index("--kind") + 1] if "--kind" in sys.argv else None
    run(int(args[0]) if args and args[0].isdigit() else 60, kind)
