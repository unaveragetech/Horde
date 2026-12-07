"""Pre-translated XMage card definitions (built offline by `python -m mtgengine.xm.build`).

The engine never needs Java or the XMage sources at run time: `build` pickles the translated abilities and
`parse_card` falls back to them for cards the English template parser can't fully read.
"""
from __future__ import annotations

import pickle
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "xm_overlay.pkl"
_cache = None


def lookup(name: str):
    global _cache
    if _cache is None:
        try:
            _cache = pickle.loads(PATH.read_bytes()) if PATH.exists() else {}
        except Exception:
            _cache = {}
    ab = _cache.get(name)
    if ab is None:
        return None
    import copy
    return copy.deepcopy(ab)
