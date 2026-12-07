"""Tutor for the XMage-backed table: an observer that explains, never plays.

It reads the same snapshot the player sees (own hand only) plus Wizards' rulings and the Comprehensive
Rules from data/oracle.db.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

DB = Path(__file__).parent / "data" / "oracle.db"

STEP_HELP = {
    "UNTAP": "Untap step: the active player untaps everything. Nobody gets priority.",
    "UPKEEP": "Upkeep: 'at the beginning of your upkeep' triggers go on the stack. Players get priority.",
    "DRAW": "Draw step: the active player draws, then everyone may act.",
    "PRECOMBAT_MAIN": "First main phase: the only time (with main 2) you can play a land or cast sorcery-speed spells, and only with an empty stack.",
    "BEGIN_COMBAT": "Beginning of combat: last chance to act before attackers are chosen.",
    "DECLARE_ATTACKERS": "Declare attackers: the active player chooses attackers and whom each attacks. Attackers tap (unless vigilance).",
    "DECLARE_BLOCKERS": "Declare blockers: each defending player chooses blockers. An attacker blocked by a creature stays blocked.",
    "FIRST_COMBAT_DAMAGE": "First-strike damage step: only first strikers and double strikers deal damage.",
    "COMBAT_DAMAGE": "Combat damage: all remaining combatants deal damage at once. Commander damage of 21 from one commander eliminates a player.",
    "END_COMBAT": "End of combat: 'until end of combat' effects end.",
    "POSTCOMBAT_MAIN": "Second main phase: play a land you held back, or cast creatures after seeing combat.",
    "END_TURN": "End step: 'at the beginning of the end step' triggers, then cleanup (discard to 7, damage wears off).",
    "CLEANUP": "Cleanup: discard to seven; damage wears off and 'until end of turn' effects end.",
}


def _db():
    return sqlite3.connect(DB)


def rulings_for(name: str, limit: int = 2) -> list[str]:
    try:
        c = _db()
        row = c.execute("select oracle_id from oracle where name = ? collate nocase", (name,)).fetchone()
        if not row:
            row = c.execute("select oracle_id from oracle where name like ? collate nocase limit 1", (name + " //%",)).fetchone()
        if not row:
            return []
        return [r[0] for r in c.execute("select comment from rulings where oracle_id=? order by published desc limit ?", (row[0], limit))]
    except Exception:
        return []


def cr(rule: str) -> str:
    try:
        r = _db().execute("select text from cr where rule=? or rule=?", (rule, rule + ".")).fetchone()
        return r[0] if r else ""
    except Exception:
        return ""


def advise(state: dict | None, ask: dict | None) -> list[dict]:
    out: list[dict] = []
    if not state:
        return [{"title": "Waiting", "text": "The table is still being set up."}]
    step = state.get("step", "")
    me = state["viewer"]
    players = {p["id"]: p for p in state["players"]}
    mine = players.get(me, {})
    mine_turn = state["active"] == me
    if step in STEP_HELP:
        who = "your" if mine_turn else players.get(state["active"], {}).get("name", "someone") + "'s"
        out.append({"title": f"Now: {step.replace('_', ' ').title()} ({who} turn)", "text": STEP_HELP[step]})
    stack = state.get("stack", [])
    if stack:
        top = stack[0]
        lines = " → ".join(f"{s['name']}" for s in stack)
        out.append({"title": "The stack resolves top-first", "text":
                    f"Order of resolution: {lines}. The newest object resolves first (last in, first out). "
                    f"{top['name']} is next" + (f" and targets {', '.join(top['targets'])}" if top.get("targets") else "") +
                    ". After each resolution every player gets priority again before the next one. "})
        for s in stack[:3]:
            for r in rulings_for(s["name"], 1):
                out.append({"title": f"Ruling — {s['name']}", "text": r})
    layers = state.get("layers", [])
    if layers:
        byl = {}
        for e in layers:
            byl.setdefault(e["layer"], []).append(e["src"])
        rank = ["CopyEffects_1", "ControlChangingEffects_2", "TextChangingEffects_3", "TypeChangingEffects_4",
                "ColorChangingEffects_5", "AbilityAddingRemovingEffects_6", "PTChangingEffects_7"]
        order = "; ".join(f"layer {k.split('_')[-1]}: {', '.join(dict.fromkeys(byl[k]))}" for k in rank if k in byl)
        out.append({"title": "Layers are active (rule 613)", "text":
                    f"Continuous effects apply in layer order — copy, control, text, type, color, abilities, then power/toughness "
                    f"(7a characteristic-defining, 7b set, 7c modify, 7d switch). Within a layer, timestamp order decides unless one depends on another. "
                    f"Currently: {order}."})
    if ask:
        k = ask["kind"]
        opts = [o["label"] for o in ask["options"]]
        if k == "priority":
            lands = [o for o in opts if re.search(r"Play (a )?\w*", o) and "Play" in o]
            if mine_turn and step in ("PRECOMBAT_MAIN", "POSTCOMBAT_MAIN") and not stack:
                if lands:
                    out.append({"title": "Suggestion", "text": "You haven't used your land drop — play a land first, then spend mana. One land per turn."})
                else:
                    out.append({"title": "Suggestion", "text": "No land to play. Cast your most mana-efficient spells; commanders cost {2} more each time they've been cast from the command zone."})
            elif stack:
                out.append({"title": "Suggestion", "text": "You may respond with instants/abilities (they resolve before what's on the stack), or pass to let the top object resolve."})
            else:
                out.append({"title": "Suggestion", "text": "Nothing needs doing. Pass priority — if all players pass with an empty stack, the game moves to the next step."})
        elif k == "attackers":
            out.append({"title": "Attacking in a pod", "text": "Attack the opponent with the weakest board or the one you can pressure for commander damage. Keep blockers back against players with bigger boards; remember each attacker can only be blocked once you declare it."})
        elif k == "blockers":
            out.append({"title": "Blocking", "text": "Block when your creature survives or trades up. Chump-blocking is right only when the damage would be lethal. Multiple blockers can gang up on one attacker."})
        elif k == "mulligan":
            out.append({"title": "Mulligan", "text": "Keep hands with 2–4 lands and some plays. In Commander the first mulligan is free (you draw 7, then bottom one)."})
        elif k == "target":
            out.append({"title": "Targeting", "text": "Targets are chosen when the spell goes on the stack; if every target is illegal on resolution, the spell does nothing (it 'fizzles')."})
        for o in opts[:6]:
            nm = o.split(" — ")[0].split(" 0/")[0]
            for r in rulings_for(nm, 1):
                out.append({"title": f"Ruling — {nm}", "text": r})
    return out
