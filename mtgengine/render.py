"""Text rendering and JSON-safe views of the game state.

`view_dict` is the contract a graphical (e.g. Android) client consumes: it contains
only what the given player may see - their own hand and the public board.
"""
from __future__ import annotations

from collections import Counter

from .eye import Eye
from .game import STEP_NAMES


def perm_line(g, o) -> str:
    bits = [o.name]
    if g.is_creature(o):
        bits.append(f"{g.power(o)}/{g.toughness(o)}")
        if o.damage:
            bits.append(f"dmg {o.damage}")
    if "planeswalker" in o.d.types:
        bits.append(f"loyalty {o.counters['loyalty']}")
    if o.counters["+1/+1"]:
        bits.append(f"+1/+1×{o.counters['+1/+1']}")
    kws = sorted(k for k in g.kws_of(o) if k in ("flying", "reach", "first strike", "double strike", "deathtouch",
                                                    "lifelink", "trample", "vigilance", "haste", "menace",
                                                    "hexproof", "indestructible", "defender"))
    if kws:
        bits.append(",".join(kws))
    if o.attached_to is not None:
        bits.append(f"on {o.attached_to.name}")
    if o.is_commander:
        bits.append("CMDR")
    if o.tapped:
        bits.append("(tapped)")
    elif g.is_creature(o) and g.summoning_sick(o) and o.controller is g.active:
        bits.append("(summoning sick)")
    return " ".join(bits)


def lands_summary(g, p) -> str:
    c = Counter()
    for o in g.battlefield:
        if o.controller is p and "land" in o.d.types:
            c[(o.name, o.tapped)] += 1
    by = {}
    for (n, t), k in c.items():
        tot, tp = by.get(n, (0, 0))
        by[n] = (tot + k, tp + (k if t else 0))
    return ", ".join(f"{n} ×{t}" + (f" ({tp} tapped)" if tp else "") for n, (t, tp) in sorted(by.items())) or "none"


def player_block(g, p, viewer) -> str:
    me = p is viewer
    tag = " (YOU)" if me else ""
    cmd = []
    for o in p.command:
        tax = 2 * p.cmd_casts[o.id]
        cmd.append(f"{o.name} [command zone{', tax +' + str(tax) if tax else ''}]")
    for o in g.battlefield:
        if o.controller is p and o.is_commander:
            cmd.append(f"{o.name} [battlefield]")
    hit = [f"{c.name} {viewer.cmd_damage[c.id]}/21" for q in g.alive for c in q.command + [x for x in g.battlefield if x.is_commander and x.owner is q]
           if q is not viewer and viewer.cmd_damage[c.id]] if me else []
    out = [f"■ {p.name}{tag} — {p.deck_name}   Life {p.life}  Hand {len(p.hand)}  Library {len(p.library)}  "
           f"Graveyard {len(p.graveyard)}" + ("  [ACTIVE]" if g.active is p else "") + ("  [OUT]" if p.lost else "")]
    if cmd:
        out.append("   Commander: " + "; ".join(cmd))
    if hit:
        out.append("   Commander damage taken: " + ", ".join(hit))
    cre = [o for o in g.battlefield if o.controller is p and "land" not in o.d.types]
    for o in cre:
        out.append("   • " + perm_line(g, o))
    out.append("   Lands: " + lands_summary(g, p))
    if p.pool:
        out.append("   Mana pool: " + " ".join(f"{k}×{v}" for k, v in p.pool.items()))
    return "\n".join(out)


def board_text(g, viewer) -> str:
    rnd = (g.turn - 1) // max(1, len(g.players)) + 1
    head = f"═══ Round {rnd} · Turn {g.turn} · {g.active.name}'s {STEP_NAMES.get(g.step, g.step)} ═══"
    parts = [head]
    others = [p for p in g.players if p is not viewer]
    for p in others:
        parts.append(player_block(g, p, viewer))
    if g.stack:
        parts.append("Stack (top first): " + " | ".join(g.describe_stack()))
    parts.append(player_block(g, viewer, viewer))
    return "\n".join(parts)


def hand_text(g, viewer) -> str:
    if not viewer.hand:
        return "Your hand is empty."
    lines = []
    for i, o in enumerate(viewer.hand, 1):
        d = o.d
        pt = f" {d.power}/{d.toughness}" if d.power is not None else ""
        flag = ""
        if any((not a.complete) and a.kind != "keyword" for a in d.abilities):
            flag = "   (!) engine only partly supports this card"
            if ("instant" in d.types or "sorcery" in d.types) and not any(
                    a.effects or any(m[0] for m in a.modes) for a in d.abilities if a.kind == "spell"):
                flag = "   (!) not yet supported - can't be cast"
        lines.append(f"  {i:>2}. {d.name} {d.mana_cost}  {d.type_line.split('—')[0].strip()}{pt}{flag}")
    return "Your hand:\n" + "\n".join(lines)


def view_dict(g, viewer) -> dict:
    """JSON-serialisable snapshot for a client UI (hidden information removed)."""
    def card(o, full=True):
        d = o.d
        r = {"id": o.id, "name": d.name, "types": sorted(d.types), "mana_cost": d.mana_cost, "text": d.text}
        if g.is_creature(o) and o.zone == "battlefield":
            r.update(power=g.power(o), toughness=g.toughness(o), damage=o.damage)
        elif d.power is not None:
            r.update(power=d.power, toughness=d.toughness)
        if o.zone == "battlefield":
            r.update(tapped=o.tapped, counters=dict(o.counters), commander=o.is_commander,
                     attached_to=o.attached_to.id if o.attached_to else None,
                     keywords=sorted(g.kws_of(o)))
        return r
    return {
        "turn": g.turn, "step": g.step, "active": g.active.idx if g.active else None, "you": viewer.idx,
        "over": g.over, "winner": g.winner.idx if g.winner else None,
        "players": [{
            "idx": p.idx, "name": p.name, "deck": p.deck_name, "life": p.life, "lost": p.lost,
            "hand_count": len(p.hand), "library_count": len(p.library),
            "hand": [card(o) for o in p.hand] if p is viewer else None,
            "graveyard": [card(o) for o in p.graveyard],
            "command": [card(o) for o in p.command],
            "commander_tax": {o.id: 2 * p.cmd_casts[o.id] for o in p.command},
            "commander_damage_taken": {str(k): v for k, v in p.cmd_damage.items()},
            "mana_pool": dict(p.pool),
            "battlefield": [card(o) for o in g.battlefield if o.controller is p],
        } for p in g.players],
        "stack": g.describe_stack(),
        "attackers": {str(k): v.idx for k, v in g.attackers.items()},
        "log": [t for _, t in g.log[-30:]],
    }
