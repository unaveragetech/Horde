"""The tutor: a coach who sits *behind* the human player.

The tutor is not a player. It never acts and never changes the game; it observes the
event stream and reads the board only through the user's own `Eye` - so it knows
exactly what the user knows (their hand, the public board) and nothing more.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ai import HARM, Planner, def_value, tags_of
from .eye import Eye

GLOSSARY = {
    "flying": "Can only be blocked by creatures with flying or reach.",
    "reach": "Can block creatures with flying.",
    "first strike": "Deals combat damage before creatures without first strike; can kill a blocker before it hits back.",
    "double strike": "Deals first-strike damage and regular damage - twice the damage per combat.",
    "deathtouch": "Any amount of damage from this creature is lethal to a creature.",
    "lifelink": "Damage dealt by this creature also gains its controller that much life.",
    "trample": "Excess combat damage beyond lethal to blockers goes to the defending player.",
    "vigilance": "Attacking doesn't cause this creature to tap, so it can still block next turn.",
    "haste": "Can attack and use {T} abilities the turn it comes under your control.",
    "defender": "Can't attack, but can block.",
    "menace": "Can't be blocked except by two or more creatures.",
    "hexproof": "Can't be the target of spells or abilities your opponents control.",
    "indestructible": "Isn't destroyed by lethal damage or 'destroy' effects. (Exile and -X/-X still work.)",
    "flash": "You may cast this spell any time you could cast an instant.",
    "ward": "Whenever this becomes the target of a spell/ability an opponent controls, counter it unless that player pays the ward cost.",
    "summoning sickness": "A creature can't attack or use {T} abilities until you've controlled it since the start of your turn.",
    "commander tax": "Each time you recast your commander from the command zone it costs {2} more.",
    "commander damage": "If a single commander deals 21 combat damage to a player in total, that player loses - even with life left.",
    "stack": "Spells and abilities wait on the stack and resolve last-in-first-out. Players can respond before anything resolves.",
    "priority": "The right to cast spells or activate abilities. The active player gets it first; when all players pass in a row, the top of the stack resolves (or the step ends).",
    "state-based actions": "Rules checks the game does automatically: 0 life loses, lethal damage destroys, the legend rule, etc.",
    "mana value": "The total of a card's mana cost (an {X} counts as 0 on the battlefield).",
    "color identity": "All colors in a card's cost and rules text. In Commander your deck can only contain cards within your commander's identity.",
    "tap": "Turn a permanent sideways. Tapped permanents can't attack, block or be tapped again for mana until they untap.",
    "sorcery speed": "Only during your own main phase while the stack is empty.",
    "instant speed": "Any time you have priority - including on opponents' turns and in response to spells.",
    "upkeep": "The step after untap where 'at the beginning of your upkeep' abilities trigger.",
    "library": "Your deck. If you must draw from an empty library you lose.",
    "graveyard": "Where your discarded/destroyed cards and used instants & sorceries go. It is public information.",
    "command zone": "Where your commander waits. You can cast it from there; if it would go elsewhere you may return it here instead.",
}

STEP_PRIMER = {
    "untap": "Untap step: your permanents untap. Nobody gets priority here.",
    "upkeep": "Upkeep: 'at the beginning of upkeep' abilities trigger. Players may cast instants.",
    "draw": "Draw step: you draw a card, then players may act.",
    "main1": "Precombat main: play ONE land and cast any spell. Creatures cast now can't attack this turn (summoning sickness) unless they have haste.",
    "begin_combat": "Beginning of combat: last chance to act before attackers are chosen (e.g. tap a potential blocker).",
    "declare_attackers": "Declare attackers: the active player chooses which creatures attack, and which player each attacks.",
    "declare_blockers": "Declare blockers: each defending player assigns untapped creatures to block attackers heading at them.",
    "first_strike_damage": "First-strike damage: first strikers and double strikers deal damage before everything else.",
    "combat_damage": "Combat damage: attackers and blockers deal damage simultaneously.",
    "end_combat": "End of combat: 'at end of combat' effects happen; attacking is over.",
    "main2": "Postcombat main: your second chance to play a land (if you haven't) and cast spells. Casting creatures here hides information from opponents until combat is over.",
    "end_step": "End step: 'at the beginning of the end step' triggers; a good time for instant-speed plays.",
    "cleanup": "Cleanup: discard down to seven cards; damage wears off and 'until end of turn' effects end.",
}


@dataclass
class Advice:
    headline: str
    picks: list = field(default_factory=list)         # [(action, reason)]
    warnings: list = field(default_factory=list)
    concepts: list = field(default_factory=list)

    def text(self) -> str:
        out = [f"TUTOR: {self.headline}"]
        for i, (a, why) in enumerate(self.picks, 1):
            out.append(f"  {i}. {a.label}" + (f"\n       why: {why}" if why else ""))
        for w in self.warnings:
            out.append(f"  ! {w}")
        for c in self.concepts:
            out.append(f"  i {c}")
        return "\n".join(out)


class Tutor:
    def __init__(self, game, user, verbosity: int = 1):
        self.game = game
        self.user = user
        self.eye = Eye(game, user)
        self.planner = Planner("midrange")
        self.verbosity = verbosity           # 0 off, 1 key moments, 2 chatty (beginner)
        self.notes: list = []                # queued unsolicited comments for the UI to display
        self._seen_first: set = set()
        self.seen_cards: dict = {}           # opponent idx -> set of card names seen
        game.listeners.append(self._on_event)

    # ------------------------------------------------------------ observation
    def _say(self, text, key=None, level=1):
        if self.verbosity < level:
            return
        if key is not None:
            if key in self._seen_first:
                return
            self._seen_first.add(key)
        self.notes.append(text)

    def drain(self) -> list:
        n, self.notes = self.notes, []
        return n

    def _on_event(self, ev):
        g, me = self.game, self.user
        t, d = ev.type, ev.data
        if t == "turn_start" and d["player"] is me:
            self._say("It's your turn. Untap, upkeep and draw happen automatically; you'll get priority in your main phase.",
                      key="first_turn", level=2)
        if t == "cast":
            obj, who = d["obj"], d["player"]
            if who is not me:
                self.seen_cards.setdefault(who.idx, set()).add(obj.name)
                tg = tags_of(obj.d)
                if "counter" in tg:
                    self._say(f"{who.name} is casting a counterspell ({obj.name}). Blue decks keep mana open for these - "
                              "bait with a smaller spell first when you can.", key=("counter", who.idx))
                elif "sweeper" in tg:
                    self._say(f"{obj.name} is a board wipe. Holding some creatures back from the battlefield is how you play around these.",
                              key=("sweeper", who.idx))
                elif "removal" in tg:
                    self._say(f"{who.name} cast removal ({obj.name}). Removal usually goes to the biggest threat - "
                              "consider that when choosing which creature to invest in.", key=("removal", who.idx), level=2)
                elif "ramp" in tg:
                    self._say(f"{who.name} is ramping ({obj.name}) - expect big plays a turn or two early.", key=("ramp", who.idx), level=2)
        if t == "etb" and d["player"] is not me and "creature" in d["obj"].d.types and d["obj"].is_commander:
            self._say(f"{d['player'].name}'s commander {d['obj'].name} is on the battlefield. Type 'o' to see how that deck wants to win.",
                      key=("cmdr", d["player"].idx))
        if t == "damage_player" and d.get("player") is me and me.life <= 15:
            self._say(f"Your life is {me.life}. In a 4-player game you can afford to be aggressive early, but keep blockers back once you're below ~15.",
                      key=("lowlife", me.life // 10), level=1)
        if t == "combat_damage_player" and d["victim"] is me and d["obj"].is_commander:
            dmg = me.cmd_damage[d["obj"].id]
            if dmg >= 11:
                self._say(f"Commander damage warning: {d['obj'].name} has dealt you {dmg}/21. At 21 you lose, whatever your life total is. "
                          "Chump-block it or remove it.", key=("cmd", d["obj"].id, dmg // 7))
        if t == "step_begin" and d["step"] == "declare_blockers" and g.active is not me:
            if any(g.attackers.get(o.id) is me for o in g.battlefield):
                self._say("You're being attacked: choose which untapped creatures block. A blocker deals and takes damage "
                          "simultaneously; chump-blocking trades a creature for life.", key="blockprimer", level=2)

    # ------------------------------------------------------------ on request
    def primer(self) -> str:
        return STEP_PRIMER.get(self.game.step, "")

    def explain_term(self, term: str) -> str:
        term = term.strip().lower()
        if term in GLOSSARY:
            return f"{term}: {GLOSSARY[term]}"
        close = [k for k in GLOSSARY if term in k or k in term]
        if close:
            return "\n".join(f"{k}: {GLOSSARY[k]}" for k in close[:3])
        return f"I don't have a glossary entry for '{term}'. Try: {', '.join(sorted(GLOSSARY)[:12])}…"

    def explain_card(self, o) -> str:
        d = o.d
        lines = [f"{d.name}  {d.mana_cost}  — {d.type_line}"]
        if d.power is not None:
            lines.append(f"  {d.power}/{d.toughness}")
        lines.append("  " + (d.text or "(no rules text)").replace("\n", "\n  "))
        kws = [k for k in d.keywords if k in GLOSSARY]
        for k in kws:
            lines.append(f"  · {k}: {GLOSSARY[k]}")
        tg = tags_of(d)
        role = [r for r in ("ramp", "removal", "sweeper", "counter", "draw", "token", "anthem", "equipment") if r in tg]
        if role:
            lines.append(f"  Role in a deck: {', '.join(role)}.")
        if any(not a.complete for a in d.abilities if a.kind != "keyword"):
            lines.append("  ⚠ The engine only partly implements this card's text; the judge will tell you what it skips.")
        return "\n".join(lines)

    def opponent_brief(self, p) -> str:
        cmd = ", ".join(o.name for o in p.command + [x for x in self.eye.board(p) if x.is_commander])
        seen = sorted(self.seen_cards.get(p.idx, []))
        out = [f"{p.name} — {p.deck_name}", f"  Commander: {cmd or '?'}  | life {p.life} | hand {len(p.hand)} cards"
               f" | board {len([o for o in self.eye.board(p) if 'land' not in o.d.types])} non-lands"]
        if p.strategy:
            out.append(f"  How this deck plays: {p.strategy}")
        if seen:
            out.append(f"  Cards you've seen them cast: {', '.join(seen[:12])}")
        out.append(f"  Threat level: {self.eye.threat_to(p):.1f} (higher = more dangerous right now)")
        return "\n".join(out)

    def explain_stack(self) -> str:
        g = self.game
        if not g.stack:
            return "The stack is empty. Nothing is waiting to resolve."
        lines = ["Stack (top resolves first):"]
        for s in g.describe_stack():
            lines.append("  • " + s)
        top = g.stack[-1]
        if top.ctrl is self.user:
            lines.append("That's yours on top. If everyone passes, it resolves next.")
        else:
            lines.append(f"{top.ctrl.name}'s {top.src.name} is on top. You can respond with an instant (or flash) before it resolves, "
                         "or pass to let it happen.")
        return "\n".join(lines)

    # ------------------------------------------------------------ advice
    def hint(self, legal: list) -> Advice:
        g, me, eye = self.game, self.user, self.eye
        acts = [a for a in legal if a.kind != "pass"]
        hand_lands = [o for o in me.hand if "land" in o.d.types]
        warnings, concepts = [], []
        step = g.step
        if g.stack:
            top = g.stack[-1]
            if top.ctrl is not me:
                head = f"{top.src.name} is on the stack. Respond only if one of your instants really changes the outcome."
            else:
                head = "Your spell/ability is on the stack - passing priority lets it resolve."
            concepts.append(GLOSSARY["stack"])
        elif g.active is me and step in ("main1", "main2"):
            head = "Your main phase. The usual order: land first, then ramp, then your best threat."
            if hand_lands and me.land_drops == 0:
                warnings.append("You haven't played a land this turn and you have one in hand.")
        elif g.active is not me:
            head = f"It's {g.active.name}'s turn. You only need to act if you hold an instant worth casting."
        else:
            head = STEP_PRIMER.get(step, "")
        ranked = self.planner.rank(eye, legal)
        picks = []
        for s, a, why in ranked[:3]:
            if s < 0.5:
                continue
            picks.append((a, why))
        if not picks and acts:
            head += " Nothing here is clearly worth doing - passing is fine."
        if not acts:
            head += " You have no legal plays besides passing."
        for s, a, why in ranked[:6]:
            if a.partial:
                warnings.append(f"{a.obj.name}: the engine only partially implements this card.")
                break
        counters = [o for o in me.hand if "counter" in tags_of(o.d)]
        if counters and g.active is me and step == "main2":
            concepts.append("You're holding a counterspell: leaving mana untapped on your own turn lets you counter on theirs.")
        return Advice(head, picks, warnings, concepts)

    def check_pass(self, legal: list) -> list:
        """Called when the user is about to pass in a main phase: warn about wasted resources."""
        g, me = self.game, self.user
        out = []
        if g.active is me and g.step in ("main1", "main2") and not g.stack:
            if me.land_drops == 0 and any("land" in o.d.types for o in me.hand):
                out.append("You still have a land to play this turn.")
            castable = [a for a in legal if a.kind == "cast" and not a.partial]
            if castable and g.step == "main2":
                names = ", ".join(sorted({a.obj.name for a in castable})[:3])
                out.append(f"You can still cast: {names}. Passing wastes this mana (unless you're holding it for a counterspell/instant).")
            if g.step == "main1" and any(g.can_attack_with(o) for o in g.battlefield if o.controller is me):
                pass
        return out

    def attack_advice(self, cands: list, opponents: list) -> str:
        eye = self.eye
        lines = ["Attack planning:"]
        for q in opponents:
            blockers = [b for b in eye.creatures(q) if not b.tapped]
            lines.append(f"  {q.name}: life {q.life}, {len(blockers)} untapped potential blocker(s)"
                         + (f" (biggest: {max(blockers, key=eye.value).name} {eye.power(max(blockers, key=eye.value))}/"
                            f"{eye.toughness(max(blockers, key=eye.value))})" if blockers else ""))
        free = [q for q in opponents if not [b for b in eye.creatures(q) if not b.tapped]]
        if free:
            lines.append(f"  Open target: {', '.join(q.name for q in free)} has no untapped blockers - attacking them is free damage.")
        threat = max((eye.potential_damage_next_turn(q) for q in opponents), default=0)
        if threat >= self.user.life * 0.5:
            lines.append(f"  Careful: opponents can threaten ~{threat} damage next turn and you're at {self.user.life}. Keep a blocker home.")
        lines.append("  Tip: an attacker taps (except vigilance) and then can't block on the opponents' turns.")
        return "\n".join(lines)

    def block_advice(self, attackers: list, blockers: list) -> str:
        eye, me = self.eye, self.user
        lines = ["Block planning:"]
        total = sum(eye.power(a) for a in attackers)
        lines.append(f"  Incoming damage: {total} (you're at {me.life}).")
        for a in attackers:
            kill = [b for b in blockers if eye.power(b) >= eye.toughness(a) or eye.has(b, "deathtouch")]
            live = [b for b in blockers if eye.toughness(b) > eye.power(a)]
            good = [b for b in kill if b in live]
            if good:
                lines.append(f"  {a.name} ({eye.power(a)}/{eye.toughness(a)}): block with {good[0].name} - it kills the attacker and survives.")
            elif kill:
                lines.append(f"  {a.name}: {kill[0].name} would trade with it (both die).")
            elif live:
                lines.append(f"  {a.name}: {live[0].name} survives a block but won't kill it - a safe 'wall' block.")
            else:
                lines.append(f"  {a.name}: no good block; only chump-block if you'd otherwise be in danger.")
            if a.is_commander:
                lines.append(f"    (It's a commander: you've taken {me.cmd_damage[a.id]}/21 from it so far.)")
        return "\n".join(lines)
