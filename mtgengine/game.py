"""The rules engine core: zones, characteristics, state-based actions, triggers,
turn structure and the priority/stack loop (CR 100-120, 400-408, 500-514, 603-704, 903).

The engine is the referee: agents (human UI or AI) only ever *propose* actions.
Everything is validated here and illegal proposals are rejected with a ruling.
"""
from __future__ import annotations

import asyncio
import random
from collections import Counter
from typing import Optional

from .abilities import Filter, SIMPLE_KW
from .actions import ActionsMixin
from .combat import CombatMixin
from .effects import EffectsMixin
from .state import Action, Choice, Event, GameOver, IllegalAction, Obj, Player, StackItem

STEPS = ["untap", "upkeep", "draw", "main1", "begin_combat", "declare_attackers", "declare_blockers",
         "first_strike_damage", "combat_damage", "end_combat", "main2", "end_step", "cleanup"]
STEP_NAMES = {
    "untap": "Untap step", "upkeep": "Upkeep", "draw": "Draw step", "main1": "Precombat main phase",
    "begin_combat": "Beginning of combat", "declare_attackers": "Declare attackers",
    "declare_blockers": "Declare blockers", "first_strike_damage": "First-strike damage",
    "combat_damage": "Combat damage", "end_combat": "End of combat",
    "main2": "Postcombat main phase", "end_step": "End step", "cleanup": "Cleanup step",
}
MAIN_STEPS = ("main1", "main2")


class Game(ActionsMixin, EffectsMixin, CombatMixin):
    MAX_ACTIONS_PER_PRIORITY = 400

    def __init__(self, seats: list, seed: Optional[int] = None, echo=None, max_turns: int = 200):
        """seats: list of dicts {name, agent, deck(Deck)}.  First seat is conventionally the human."""
        self.rng = random.Random(seed)
        self.echo = echo
        self.max_turns = max_turns
        self.players: list[Player] = []
        self.battlefield: list[Obj] = []
        self.exile: list[Obj] = []
        self.stack: list[StackItem] = []
        self.pending: list[StackItem] = []
        self.temps: list[dict] = []
        self.listeners: list = []
        self.log: list[tuple[int, str]] = []
        self.events: list[Event] = []
        self.turn = 0
        self.step = "setup"
        self.active: Optional[Player] = None
        self.attackers: dict = {}          # obj id -> defending Player
        self.blockers: dict = {}           # attacker id -> [blocker Obj]
        self.over = False
        self.winner: Optional[Player] = None
        self._id = 0
        self._ts = 0
        self._cache: Optional[dict] = None
        self.first_player: Optional[Player] = None
        self.combat_damage_dealt: set = set()
        self.extra_notes: list = []
        self.errors: list = []
        for i, s in enumerate(seats):
            p = Player(i, s["name"], s.get("agent"))
            deck = s["deck"]
            p.deck_name = deck.name
            p.strategy = deck.strategy
            p.archetype = deck.archetype
            if p.agent is not None:
                p.agent.player = p
            self.players.append(p)
            self._load_deck(p, deck)

    # ------------------------------------------------------------ setup
    def new_obj(self, d, owner: Player, token=False) -> Obj:
        self._id += 1
        o = Obj(self._id, d, owner, token or d.token)
        return o

    def _load_deck(self, p: Player, deck):
        ident: set = set()
        for cd in deck.commanders:
            o = self.new_obj(cd, p)
            o.is_commander = True
            o.zone = "command"
            p.command.append(o)
            ident |= set(cd.color_identity)
        p.identity = ident
        for cd in deck.cards:
            o = self.new_obj(cd, p)
            o.zone = "library"
            p.library.append(o)
        self.rng.shuffle(p.library)

    # ------------------------------------------------------------ logging / events
    def say(self, text: str, kind: str = "log"):
        self.log.append((self.turn, text))
        ev = Event("say", {"text": text, "kind": kind}, self.turn, self.step)
        for l in self.listeners:
            l(ev)
        if self.echo:
            self.echo(text)

    def judge(self, text: str):
        self.say(f"[Judge] {text}", "judge")

    def emit(self, etype: str, **data):
        ev = Event(etype, data, self.turn, self.step)
        self.events.append(ev)
        if len(self.events) > 2000:
            del self.events[:1000]
        self._collect_triggers(ev)
        if etype == "end_step" and getattr(self, "monarch", None) is data.get("player") and data.get("player") is not None \
                and not data["player"].lost:
            self.say(f"{data['player'].name} is the monarch and draws a card.")
            self.draw(data["player"], 1)
        for l in self.listeners:
            l(ev)
        return ev

    def invalidate(self):
        self._cache = None

    # ------------------------------------------------------------ helpers
    @property
    def alive(self) -> list:
        return [p for p in self.players if not p.lost]

    def opponents(self, p: Player) -> list:
        return [q for q in self.alive if q is not p]

    def next_alive(self, p: Player) -> Player:
        n = len(self.players)
        i = p.idx
        for _ in range(n):
            i = (i + 1) % n
            if not self.players[i].lost:
                return self.players[i]
        return p

    def apnap(self) -> list:
        out, p = [], self.active
        for _ in range(len(self.players)):
            if not p.lost:
                out.append(p)
            p = self.players[(p.idx + 1) % len(self.players)]
        return out

    def objs_controlled(self, p: Player) -> list:
        return [o for o in self.battlefield if o.controller is p]

    # ------------------------------------------------------------ characteristics
    def _statics(self):
        if self._cache is None:
            self._cache = {"statics": None, "kw": {}, "pt": {}}
        c = self._cache
        if c["statics"] is None:
            c["statics"] = [(o, ab.static) for o in self.battlefield for ab in o.d.abilities
                            if ab.kind == "static" and ab.static and ab.static.kind == "buff"]
        return c["statics"]

    def types_of(self, o: Obj) -> set:
        return set(o.d.types)

    def subtypes_of(self, o: Obj) -> set:
        return set(o.d.subtypes)

    def colors_of(self, o: Obj) -> set:
        return set(o.d.colors)

    def cond_ok(self, src: Obj, cnd) -> bool:
        k = cnd[0]
        ctrl = src.controller
        if k == "turn_you":
            return self.active is ctrl
        if k == "turn_opp":
            return self.active is not ctrl
        if k == "control":
            return any(cnd[1].matches(self, x, ctrl, src) and x.controller is ctrl for x in self.battlefield)
        if k == "opp_control":
            return any(cnd[1].matches(self, x, ctrl, src) and x.controller is not ctrl for x in self.battlefield)
        if k == "life_ge":
            return ctrl.life >= cnd[1]
        if k == "life_le":
            return ctrl.life <= cnd[1]
        if k == "attacking":
            return src.id in self.attackers
        if k == "blocking":
            return any(src in lst for lst in self.blockers.values())
        if k == "in_combat":
            return src.id in self.attackers or any(src in lst for lst in self.blockers.values())
        if k == "tapped":
            return src.tapped
        if k == "untapped":
            return not src.tapped
        if k == "counter":
            return src.counters[cnd[1]] > 0
        if k == "alone":
            return not any(x is not src and x.controller is ctrl and self.is_creature(x) for x in self.battlefield)
        if k == "kicked":
            return bool(src.kicked)
        if k == "gy_ge":
            return len(ctrl.graveyard) >= cnd[1]
        if k == "hand_ge":
            return len(ctrl.hand) >= cnd[1]
        return False

    def _applies(self, src: Obj, st, o: Obj) -> bool:
        if st.cnd is not None and not self.cond_ok(src, st.cnd):
            return False
        if st.scope == "self":
            return o is src
        if st.scope in ("enchanted", "equipped"):
            return src.attached_to is o
        return st.filt is not None and st.filt.matches(self, o, src.controller, src)

    def kws_of(self, o: Obj) -> set:
        c = self._cache
        if c is None:
            self._statics()
            c = self._cache
        if o.id in c["kw"]:
            return c["kw"][o.id]
        c["kw"][o.id] = set()          # recursion guard
        k = {x for x in o.d.keywords if x in SIMPLE_KW or x.startswith("protection")}
        if "creature" in o.d.types and "changeling" in k:
            k.discard("changeling")
        for a in o.d.abilities:
            if a.kind == "keyword" and (a.keyword in SIMPLE_KW or a.keyword.startswith("protection")):
                k.add(a.keyword)
        if o.zone == "battlefield":
            for src, st in self._statics():
                if st.kws and self._applies(src, st, o):
                    k.update(st.kws)
            for t in self.temps:
                if o.id in t["ids"]:
                    k.update(t["kws"])
        c["kw"][o.id] = k
        return k

    def has_kw(self, o: Obj, kw: str) -> bool:
        return kw in self.kws_of(o)

    def protected_from(self, o: Obj, src: Obj) -> bool:
        for k in self.kws_of(o):
            if k.startswith("protection:"):
                what = k.split(":", 1)[1]
                cols = self.colors_of(src)
                for w, sym in (("white", "W"), ("blue", "U"), ("black", "B"), ("red", "R"), ("green", "G")):
                    if w in what and sym in cols:
                        return True
                if "everything" in what or "all colors" in what:
                    return True
        return False

    def _pt(self, o: Obj):
        c = self._cache
        if c is None:
            self._statics()
            c = self._cache
        if o.id in c["pt"]:
            return c["pt"][o.id]
        if "creature" not in self.types_of(o):
            c["pt"][o.id] = (None, None)
            return None, None
        p = (o.d.power or 0) + o.counters["+1/+1"] - o.counters["-1/-1"]
        t = (o.d.toughness or 0) + o.counters["+1/+1"] - o.counters["-1/-1"]
        if o.zone == "battlefield":
            for src, st in self._statics():
                if (st.dp or st.dt) and self._applies(src, st, o):
                    p += st.dp
                    t += st.dt
            for tmp in self.temps:
                if o.id in tmp["ids"]:
                    p += tmp["dp"]
                    t += tmp["dt"]
        c["pt"][o.id] = (p, t)
        return p, t

    def power(self, o: Obj):
        return self._pt(o)[0]

    def toughness(self, o: Obj):
        return self._pt(o)[1]

    def is_creature(self, o: Obj) -> bool:
        return "creature" in self.types_of(o)

    def total_cmc(self, o) -> int:
        return int(o.d.cmc)

    # ------------------------------------------------------------ zone movement
    def _remove_from_zone(self, o: Obj):
        z = o.zone
        if z == "battlefield":
            self.battlefield.remove(o)
        elif z == "exile":
            self.exile.remove(o)
        elif z in ("library", "hand", "graveyard", "command"):
            lst = getattr(o.owner, z)
            if o in lst:
                lst.remove(o)

    def move(self, o: Obj, zone: str, *, tapped: bool = False, controller: Optional[Player] = None,
             bottom: bool = False, silent: bool = False) -> Obj:
        old = o.zone
        if old == "stack" and o.flashed:
            o.flashed = False
            if zone == "graveyard":
                zone = "exile"          # flashback (CR 702.34a)
        was_creature = "creature" in self.types_of(o)
        # Commander replacement effect (CR 903.9): owner may put it in the command zone instead.
        if o.is_commander and zone in ("graveyard", "exile", "hand", "library") and old != "command":
            self.say(f"{o.name} returns to the command zone instead of {zone}.")
            zone = "command"
        if o.is_token and zone != "battlefield":
            if old == "battlefield":
                self._leave_battlefield(o, zone, was_creature)
            o.zone = zone
            self._remove_from_zone_safe(o, old)
            self.invalidate()
            return o
        if old != zone or zone == "battlefield":
            self._remove_from_zone_safe(o, old)
        if old == "battlefield":
            self._leave_battlefield(o, zone, was_creature)
        o.zone = zone
        if zone == "battlefield":
            self._ts += 1
            o.ts = self._ts
            o.controller = controller or o.owner
            o.tapped = tapped
            o.entered_turn = self.turn
            o.damage = 0
            o.dt_damage = False
            if "planeswalker" in o.d.types and o.d.loyalty is not None:
                o.counters["loyalty"] = o.d.loyalty
            self.battlefield.append(o)
        elif zone == "library":
            if bottom:
                o.owner.library.append(o)
            else:
                o.owner.library.insert(0, o)
        elif zone in ("hand", "graveyard", "command"):
            getattr(o.owner, zone).append(o)
        elif zone == "exile":
            self.exile.append(o)
        if zone != "battlefield":
            o.controller = o.owner
        self.invalidate()
        if zone == "battlefield":
            self.emit("etb", obj=o, player=o.controller)
        elif zone == "graveyard" and old == "battlefield" and was_creature and not o.is_token:
            self.emit("dies", obj=o, player=o.controller)
        if not silent and zone == "graveyard" and old != "battlefield" and old != "stack":
            pass
        return o

    def _remove_from_zone_safe(self, o, old):
        saved = o.zone
        o.zone = old
        try:
            self._remove_from_zone(o)
        except ValueError:
            pass
        o.zone = saved

    def _leave_battlefield(self, o: Obj, to: str, was_creature: bool):
        ctrl = o.controller
        for x in list(self.battlefield):
            if x.attached_to is o:
                x.last_host = o
                x.attached_to = None
        o.attached_to = None
        o.counters.clear()
        o.damage = 0
        o.tapped = False
        o.used_loyalty = False
        self.attackers.pop(o.id, None)
        self.blockers.pop(o.id, None)
        for lst in self.blockers.values():
            if o in lst:
                lst.remove(o)
        self.invalidate()
        held, o.held = list(o.held), []
        for x in held:
            if x.zone == "exile":
                self.say(f"{x.name} returns to the battlefield as {o.name} left.")
                self.move(x, "battlefield", controller=x.owner)
        self.emit("leaves", obj=o, player=ctrl, to=to, was_creature=was_creature)
        if o.is_token and to == "graveyard" and was_creature:
            self.emit("dies", obj=o, player=ctrl)

    # ------------------------------------------------------------ drawing / losing
    def draw(self, p: Player, n: int = 1) -> list:
        got = []
        for _ in range(n):
            if p.lost:
                break
            if not p.library:
                p.drew_empty = True
                self.say(f"{p.name} tried to draw from an empty library.")
                continue
            o = p.library.pop(0)
            o.zone = "hand"
            p.hand.append(o)
            got.append(o)
            self.emit("draw", obj=o, player=p)
        self.invalidate()
        return got

    def lose(self, p: Player, reason: str):
        if p.lost:
            return
        p.lost = True
        p.lost_reason = reason
        self.say(f"*** {p.name} has lost the game: {reason} ***", "loss")
        # CR 800.4a: all objects owned by the player leave the game.
        for o in [x for x in self.battlefield if x.owner is p]:
            self._remove_from_zone_safe(o, "battlefield")
            o.zone = "gone"
        for o in [x for x in self.battlefield if x.controller is p and x.owner is not p]:
            o.controller = o.owner
        self.exile = [x for x in self.exile if x.owner is not p]
        self.stack = [i for i in self.stack if i.ctrl is not p]
        self.pending = [i for i in self.pending if i.ctrl is not p]
        for z in ("hand", "library", "graveyard", "command"):
            getattr(p, z).clear()
        self.invalidate()
        self.emit("player_lost", player=p, reason=reason)
        if len(self.alive) <= 1:
            self.over = True
            self.winner = self.alive[0] if self.alive else None

    # ------------------------------------------------------------ choices
    async def choose(self, p: Player, ch: Choice) -> list:
        """Ask a player to decide; validate; fall back to the default on bad input."""
        if not ch.options and ch.kind != "yesno":
            return []
        if len(ch.options) <= ch.min and ch.kind not in ("yesno",) and ch.min == ch.max:
            return list(ch.options)
        agent = p.agent
        picks = None
        for _ in range(3):
            try:
                picks = await agent.choose(self, p, ch) if agent else None
            except IllegalAction as e:
                self.judge(str(e))
                picks = None
                continue
            if picks is None:
                break
            picks = list(picks)
            ok = all(any(x is o or x == o for o in ch.options) for x in picks) and ch.min <= len(picks) <= ch.max
            if ok:
                return picks
            self.judge(f"Invalid selection for '{ch.prompt}': choose between {ch.min} and {ch.max} option(s).")
        if ch.default:
            return list(ch.default)
        return list(ch.options[:ch.min])

    async def ask_yes(self, p: Player, prompt: str, source=None) -> bool:
        ch = Choice("yesno", prompt, [True, False], ["Yes", "No"], 1, 1, source, [False])
        r = await self.choose(p, ch)
        return bool(r and r[0])

    # ------------------------------------------------------------ triggers
    def _event_player_of(self, ev):
        return ev.data.get("player")

    def _collect_triggers(self, ev: Event):
        t = ev.type
        if t in ("say", "step_begin"):
            pass
        cands = list(self.battlefield)
        if t == "cast" and ev.data.get("obj") is not None and ev.data["obj"] not in cands:
            cands.append(ev.data["obj"])
        if t in ("dies", "leaves"):
            o = ev.data.get("obj")
            if o is not None and o not in cands:
                cands.append(o)
        for src in cands:
            for ab in src.d.abilities:
                if ab.kind != "triggered" or ab.trigger is None or not ab.effects:
                    continue
                if not self._trigger_matches(ab, src, ev):
                    continue
                if ab.icnd is not None and not self.cond_ok(src, ab.icnd):
                    continue
                self._ts += 1
                item = StackItem(self._new_stack_id(), "ability", src, src.controller, ab, list(ab.effects),
                                 list(ab.targets), evt={"type": t, **ev.data}, text=ab.text)
                self.pending.append(item)

    def _new_stack_id(self):
        self._id += 1
        return self._id

    def _trigger_matches(self, ab, src: Obj, ev: Event) -> bool:
        tr = ab.trigger
        d = ev.data
        if tr.event == "unknown":
            return False
        if tr.event == "chapter":
            return ev.type == "chapter" and d.get("obj") is src and d.get("n") == tr.nth
        if ev.type not in tr.event.split("|"):
            return False
        ctrl = src.controller
        if src.zone != "battlefield" and not (tr.who == "self" and ev.type in ("cast", "dies", "leaves")):
            return False
        if tr.who in ("enchanted", "equipped"):
            host = src.attached_to if src.attached_to is not None else (src.last_host if ev.type == "dies" else None)
            return host is not None and d.get("obj") is host
        phase_events = ("upkeep", "draw_step", "end_step", "main1", "main2", "begin_combat")
        if ev.type in phase_events:
            pl = d["player"]
            return (tr.step_owner == "each" or (tr.step_owner == "you" and pl is ctrl)
                    or (tr.step_owner == "opp" and pl is not ctrl))
        if tr.who == "self":
            return d.get("obj") is src
        if ev.type == "cast":
            who = d.get("player")
            if tr.nth and (who is None or who.spells_cast != tr.nth):
                return False
            if tr.who == "you" and who is not ctrl:
                return False
            if tr.who == "opp" and who is ctrl:
                return False
            if tr.filt:
                spell = d["obj"]
                if tr.filt.types and not (spell.d.types & tr.filt.types):
                    return False
                if tr.filt.nontypes & spell.d.types:
                    return False
                if tr.filt.colors and not (set(spell.d.colors) & tr.filt.colors):
                    return False
            return True
        if ev.type in ("lifegain", "draw", "attack_declared", "combat_damage_player"):
            who = d.get("player")
            if tr.filt is not None and d.get("obj") is not None and not tr.filt.matches(self, d["obj"], ctrl, src):
                return False
            if tr.who == "you":
                return who is ctrl
            if tr.who == "opp":
                return who is not ctrl
            return True
        o = d.get("obj")
        if tr.filt is not None and o is not None:
            if ev.type == "leaves" and not d.get("was_creature") and "creature" in tr.filt.types and len(tr.filt.types) == 1:
                return False
            return tr.filt.matches(self, o, ctrl, src)
        return False

    async def flush_triggers(self):
        """Put pending triggered abilities on the stack in APNAP order (CR 603.3b)."""
        if not self.pending:
            return False
        order = {p.idx: i for i, p in enumerate(self.apnap())}
        items = sorted(self.pending, key=lambda it: order.get(it.ctrl.idx, 99))
        self.pending = []
        for it in items:
            if it.ctrl.lost:
                continue
            ab = it.ab
            ok = await self._choose_ability_targets(it)
            if not ok:
                continue
            if ab.optional:
                if not await self.ask_yes(it.ctrl, f"{it.src.name}: {ab.text} — do it?", it.src):
                    continue
            self.stack.append(it)
            self.say(f"Trigger: {it.src.name} — {self._short(ab.text)}", "trigger")
            self.emit("stack_push", item=it)
        return True

    @staticmethod
    def _short(t, n=110):
        t = " ".join(t.split())
        return t if len(t) <= n else t[:n - 1] + "…"

    # ------------------------------------------------------------ state-based actions (CR 704)
    async def check_state(self):
        for _ in range(60):
            changed = self._sba_pass()
            if self.over:
                return
            trig = await self.flush_triggers()
            if not changed and not trig:
                return

    @staticmethod
    def _saga_final(o: Obj) -> int:
        for ab in o.d.abilities:
            if ab.kind == "static" and ab.static is not None and ab.static.kind == "saga":
                return ab.static.n
        return 0

    def try_regenerate(self, o: Obj) -> bool:
        """CR 701.19: a regeneration shield replaces destruction: tap, remove damage and from combat."""
        if o.counters.get("regen", 0) <= 0:
            return False
        o.counters["regen"] -= 1
        o.damage = 0
        o.dt_damage = False
        o.tapped = True
        self.attackers.pop(o.id, None)
        self.blockers.pop(o.id, None)
        for lst in self.blockers.values():
            if o in lst:
                lst.remove(o)
        self.say(f"{o.name} regenerates.")
        return True

    def _sba_pass(self) -> bool:
        changed = False
        self.invalidate()
        for p in list(self.alive):
            if p.life <= 0:
                self.lose(p, "life total is 0 or less")
                changed = True
            elif p.drew_empty:
                self.lose(p, "drew from an empty library")
                changed = True
            elif p.poison >= 10:
                self.lose(p, "ten or more poison counters")
                changed = True
            else:
                worst = max(p.cmd_damage.values(), default=0)
                if worst >= 21:
                    self.lose(p, "21 or more combat damage from a single commander")
                    changed = True
        if self.over:
            return True
        doomed_creatures = []
        for o in list(self.battlefield):
            types = self.types_of(o)
            if "creature" in types:
                t = self.toughness(o)
                if t is not None and t <= 0:
                    doomed_creatures.append((o, "zero toughness"))
                elif t is not None and (o.damage >= t or (o.dt_damage and o.damage > 0)) and not self.has_kw(o, "indestructible"):
                    if not self.try_regenerate(o):
                        doomed_creatures.append((o, "lethal damage"))
            if "saga" in o.d.subtypes and self._saga_final(o) and o.counters["lore"] >= self._saga_final(o) \
                    and not any(it.src is o for it in self.stack) and not any(it.src is o for it in self.pending):
                doomed_creatures.append((o, "saga complete"))
            if "planeswalker" in types and o.counters["loyalty"] <= 0:
                doomed_creatures.append((o, "no loyalty"))
            if o.d.subtypes and "aura" in o.d.subtypes:
                tgt = o.attached_to
                if tgt is None or tgt.zone != "battlefield":
                    doomed_creatures.append((o, "aura not attached"))
            if "equipment" in o.d.subtypes and o.attached_to is not None and "creature" not in self.types_of(o.attached_to):
                o.attached_to = None
                changed = True
            if o.counters["+1/+1"] > 0 and o.counters["-1/-1"] > 0:
                k = min(o.counters["+1/+1"], o.counters["-1/-1"])
                o.counters["+1/+1"] -= k
                o.counters["-1/-1"] -= k
                changed = True
        for o, why in doomed_creatures:
            if o.zone == "battlefield":
                if why == "lethal damage":
                    self.say(f"{o.name} is destroyed ({why}).")
                self.move(o, "graveyard")
                changed = True
        # legend rule (CR 704.5j)
        seen: dict = {}
        for o in list(self.battlefield):
            if "legendary" in o.d.supertypes:
                seen.setdefault((o.controller.idx, o.d.name), []).append(o)
        for (_, nm), lst in seen.items():
            if len(lst) > 1:
                keep = max(lst, key=lambda x: x.ts)
                for x in lst:
                    if x is not keep:
                        self.say(f"Legend rule: {x.name} is put into its owner's graveyard.")
                        self.move(x, "graveyard")
                        changed = True
        if changed:
            self.invalidate()
        return changed

    # ------------------------------------------------------------ the game
    async def run(self):
        await self.setup_game()
        while not self.over:
            if self.turn >= self.max_turns:
                self.say(f"Turn limit ({self.max_turns}) reached — the game is a draw.")
                self.over = True
                break
            await self.take_turn()
            if self.over:
                break
            self.active = self.next_alive(self.active)
        if self.winner:
            self.say(f"*** {self.winner.name} wins the game! ***", "win")
        return self.winner

    async def setup_game(self):
        self.first_player = self.rng.choice(self.players)
        self.active = self.first_player
        self.say(f"{self.first_player.name} was chosen to go first.")
        for p in self.players:
            self.say(f"{p.name} plays {p.deck_name} with commander "
                     f"{', '.join(o.name for o in p.command)}.")
            self.draw(p, 7)
        # London mulligan; the first one is free in multiplayer Commander (CR 103.5c)
        for p in self.apnap():
            while True:
                keep = await p.agent.mulligan(self, p) if p.agent else True
                if keep or len(p.hand) == 0 or p.mulligans >= 6:
                    break
                p.mulligans += 1
                self.say(f"{p.name} takes a mulligan.")
                for o in p.hand:
                    o.zone = "library"
                    p.library.append(o)
                p.hand.clear()
                self.rng.shuffle(p.library)
                self.draw(p, 7)
            bottom_n = max(0, p.mulligans - 1)
            if bottom_n and p.hand:
                ch = Choice("discard", f"London mulligan: choose {bottom_n} card(s) to put on the bottom",
                            list(p.hand), [o.name for o in p.hand], bottom_n, bottom_n, None,
                            list(p.hand[-bottom_n:]))
                for o in await self.choose(p, ch):
                    p.hand.remove(o)
                    o.zone = "library"
                    p.library.append(o)
            self.say(f"{p.name} keeps a hand of {len(p.hand)}.")
        self.invalidate()

    async def run_step(self, step: str, before=None, priority=True):
        self.step = step
        self.attackers_snapshot = None
        ap = self.active
        for p in self.players:
            p.pool.clear()
        self.emit("step_begin", step=step, player=ap)
        ev_map = {"upkeep": "upkeep", "draw": "draw_step", "main1": "main1", "begin_combat": "begin_combat",
                  "main2": "main2", "end_step": "end_step"}
        if before:
            r = before()
            if asyncio.iscoroutine(r):
                await r
        if step == "main1":
            for o in list(self.battlefield):
                if o.controller is ap and o.counters.get("lore") is not None and self._saga_final(o):
                    o.counters["lore"] += 1
                    self.say(f"{o.name}: lore counter ({o.counters['lore']}).")
                    self.emit("chapter", obj=o, player=ap, n=o.counters["lore"])
        if step in ev_map:
            self.emit(ev_map[step], player=ap)
        await self.check_state()
        if self.over:
            return
        if priority:
            await self.priority_round()
        for p in self.players:
            p.pool.clear()

    async def take_turn(self):
        ap = self.active
        self.turn += 1
        ap.turn_start = self.turn
        self.say(f"━━━ Turn {self.turn}: {ap.name} ({ap.deck_name}) ━━━", "turn")
        self.emit("turn_start", player=ap)
        # untap
        self.step = "untap"
        for o in self.battlefield:
            if o.controller is ap:
                o.tapped = False
                o.used_loyalty = False
        self.act_used = set()
        self.invalidate()
        for p in self.players:
            p.land_drops = 0
            p.spells_cast = 0
        self.invalidate()
        await self.run_step("upkeep")
        if self.over:
            return
        await self.run_step("draw", before=lambda: self.draw(ap, 1))
        if self.over:
            return
        await self.run_step("main1")
        if self.over:
            return
        await self.combat_phase()
        if self.over:
            return
        await self.run_step("main2")
        if self.over:
            return
        await self.run_step("end_step")
        if self.over:
            return
        await self.cleanup()

    async def cleanup(self):
        self.step = "cleanup"
        ap = self.active
        n = len(ap.hand) - 7
        if n > 0:
            ch = Choice("discard", f"Cleanup: discard {n} card(s) down to seven", list(ap.hand),
                        [o.name for o in ap.hand], n, n, None, list(ap.hand[-n:]))
            for o in await self.choose(ap, ch):
                ap.hand.remove(o)
                o.zone = "hand"
                self.say(f"{ap.name} discards {o.name}.")
                self.move_from_hand_silent(o)
        for o in self.battlefield:
            o.damage = 0
            o.dt_damage = False
        self.temps = [t for t in self.temps if t["until"] != "eot"]
        for o in self.battlefield:
            if o.counters.get("regen"):
                o.counters["regen"] = 0
        self.attackers.clear()
        self.blockers.clear()
        self.invalidate()
        for p in self.players:
            p.pool.clear()
        self.emit("cleanup", player=ap)

    def move_from_hand_silent(self, o):
        o.zone = "hand"
        if o in o.owner.hand:
            o.owner.hand.remove(o)
        self.move(o, "graveyard")

    # ------------------------------------------------------------ priority (CR 117)
    async def priority_round(self):
        alive = self.alive
        if not alive:
            return
        holder = self.active if not self.active.lost else self.next_alive(self.active)
        passes = 0
        guard = 0
        while not self.over:
            await self.check_state()
            if self.over:
                return
            guard += 1
            if guard > self.MAX_ACTIONS_PER_PRIORITY:
                self.judge("Too many actions in one priority round; ending the round.")
                return
            if holder.lost:
                holder = self.next_alive(holder)
            action = await self.get_action(holder)
            if action.kind == "pass":
                passes += 1
                if passes >= len(self.alive):
                    if self.stack:
                        await self.resolve_top()
                        passes = 0
                        holder = self.active if not self.active.lost else self.next_alive(self.active)
                        continue
                    return
                holder = self.next_alive(holder)
            else:
                try:
                    await self.perform(holder, action)
                except IllegalAction as e:
                    self.judge(f"{holder.name}: {e}")
                    if holder.agent:
                        holder.agent.notify(self, f"Illegal: {e}")
                    continue
                passes = 0

    async def get_action(self, p: Player) -> Action:
        legal = self.legal_actions(p)
        if len(legal) == 1:
            return legal[0]
        agent = p.agent
        for attempt in range(4):
            try:
                a = await agent.act(self, p, legal)
            except IllegalAction as e:
                self.judge(str(e))
                continue
            if a is None or a.kind == "pass":
                return legal[0]
            match = [x for x in legal if x.key() == a.key()]
            if match:
                return match[0]
            self.judge(f"{p.name} proposed an action that is not legal right now ({a.label or a.kind}).")
            if agent:
                agent.notify(self, "That action isn't legal right now.")
        return legal[0]

    async def resolve_top(self):
        item = self.stack.pop()
        self.invalidate()
        self.emit("stack_pop", item=item)
        await self.resolve_item(item)
        self.invalidate()

    # ------------------------------------------------------------ misc
    def describe_stack(self) -> list:
        out = []
        for it in reversed(self.stack):
            tgts = []
            for lst in it.targets:
                for t in lst:
                    tgts.append(getattr(t, "name", str(t)))
            s = f"{it.src.name} ({it.ctrl.name})"
            if it.kind == "ability":
                s += f": {self._short(it.text, 70)}"
            if tgts:
                s += " → " + ", ".join(tgts)
            out.append(s)
        return out
