"""AI opponents.

Each seat is a `TableAI`: an async agent that plays from its seat's point of view only
(through `Eye`).  Strategy comes from the deck's archetype: ramp decks accelerate and
land fatties, control decks hold up counters and removal and sweep boards, aggro/token
decks curve out and pressure the weakest player, and everybody does threat assessment
and chooses attack targets politically, like a real Commander pod.
"""
from __future__ import annotations

import asyncio
import random
from collections import Counter
from functools import lru_cache

from .agents import Agent
from .eye import Eye
from .state import Action, Choice, Obj, Player, StackItem

PERSONA = {
    #            aggression  ramp  removal  sweeper  hold_counters  chump_threshold(life)
    "aggro":    dict(aggr=0.90, ramp=0.5, removal=0.8, sweep=0.1, hold=False, safe_life=10),
    "tokens":   dict(aggr=0.75, ramp=0.6, removal=0.7, sweep=0.1, hold=False, safe_life=12),
    "ramp":     dict(aggr=0.55, ramp=1.0, removal=0.8, sweep=0.5, hold=False, safe_life=14),
    "midrange": dict(aggr=0.60, ramp=0.7, removal=0.9, sweep=0.5, hold=False, safe_life=12),
    "control":  dict(aggr=0.35, ramp=0.7, removal=1.0, sweep=1.0, hold=True, safe_life=18),
    "combo":    dict(aggr=0.40, ramp=0.9, removal=0.7, sweep=0.3, hold=True, safe_life=15),
    "random":   dict(aggr=0.60, ramp=0.7, removal=0.9, sweep=0.5, hold=False, safe_life=12),
}
HARM = {"damage", "destroy", "exile", "bounce", "tap", "fight", "bite", "counter", "edict", "lose_life",
        "discard", "mill"}
BONUS = {"flying": 2.0, "deathtouch": 2.0, "lifelink": 1.5, "trample": 1.0, "first strike": 1.0,
         "double strike": 3.0, "haste": 0.5, "hexproof": 1.0, "indestructible": 3.0, "menace": 1.0,
         "vigilance": 0.5, "reach": 0.3}


@lru_cache(maxsize=None)
def tags_of(d) -> frozenset:
    """Strategic role(s) of a card definition, derived from the parsed abilities."""
    t = set()
    if "land" in d.types: t.add("land")
    if "creature" in d.types: t.add("creature")
    if "planeswalker" in d.types: t.add("pw")
    if "equipment" in d.subtypes: t.add("equipment")
    if "aura" in d.subtypes: t.add("aura")
    for a in d.abilities:
        ops = []
        for e in a.effects:
            ops.append(e.op)
        for m in a.modes:
            ops += [e.op for e in m[0]]
        if a.kind == "mana": t.add("ramp")
        if a.kind == "spell" or a.kind == "activated" or a.kind == "triggered":
            for e in a.effects:
                if e.op == "search" and e.a["dest"] == "battlefield" and e.a["filt"].types == {"land"}:
                    t.add("ramp")
                if e.op == "search" and e.a["dest"] == "hand": t.add("tutor")
                if e.op in ("destroy", "exile", "bounce", "damage", "edict", "fight", "bite") and a.kind == "spell":
                    if "group" in e.a and ("creature" in e.a["group"].types or "permanent" in e.a["group"].types):
                        t.add("sweeper")
                    else:
                        t.add("removal")
                if e.op == "counter" and a.kind == "spell": t.add("counter")
                if e.op == "draw" and a.kind == "spell": t.add("draw")
                if e.op == "token": t.add("token")
                if e.op in ("pump", "addcounter") and a.kind == "spell": t.add("trick")
                if e.op == "gain_life" and a.kind == "spell": t.add("life")
            if a.modes:
                if any(o in ops for o in ("counter",)): t.add("counter")
                if any(o in ops for o in ("destroy", "exile", "damage", "bounce")): t.add("removal")
                if "draw" in ops: t.add("draw")
        if a.kind == "static" and a.static and a.static.kind == "buff" and a.static.filt is not None:
            t.add("anthem")
    return frozenset(t)


def def_value(d) -> float:
    v = d.cmc * 0.4
    if "creature" in d.types:
        v += (d.power or 0) * 1.5 + (d.toughness or 0) * 0.7
        v += sum(b for k, b in BONUS.items() if k in d.keywords)
    elif "planeswalker" in d.types:
        v += 6
    v += 1.2 * sum(1 for a in d.abilities if a.kind in ("triggered", "activated") and a.complete)
    return v


class Planner:
    """Scores legal actions.  Shared by the AI seats and the tutor's hints."""

    def __init__(self, persona: str = "midrange", rng: random.Random = None):
        self.p = PERSONA.get(persona, PERSONA["midrange"])
        self.persona = persona
        self.rng = rng or random.Random()
        self.used: Counter = Counter()

    # ----------------------------------------------------------- threats
    def threat(self, eye: Eye, o: Obj) -> float:
        return eye.value(o)

    def best_enemy_targets(self, eye: Eye, include_nonc=True) -> list:
        out = []
        for q in eye.opponents:
            for o in eye.board(q):
                if "land" in o.d.types and not include_nonc:
                    continue
                out.append((eye.value(o), o))
        out.sort(key=lambda x: -x[0])
        return out

    def archenemy(self, eye: Eye) -> Player:
        """The opponent the table should worry about most (and the AI most wants to hit)."""
        best, bs = None, -1e9
        for q in eye.opponents:
            s = eye.threat_to(q) + 0.15 * (40 - eye.life(q)) * 0 + len(eye.board(q)) * 0.2
            if s > bs:
                best, bs = q, s
        return best

    # ----------------------------------------------------------- action ranking
    def rank(self, eye: Eye, legal: list, game=None) -> list:
        me = eye.me
        out = []
        top = eye.stack[-1] if eye.stack else None
        opp_spell_on_stack = top is not None and top.ctrl is not me
        my_item_on_stack = top is not None and top.ctrl is me
        lands_on_bf = eye.my_lands_total()
        hand = eye.my_hand()
        hand_lands = [o for o in hand if "land" in o.d.types]
        have_counter = any("counter" in tags_of(o.d) for o in hand)
        for a in legal:
            if a.kind == "pass":
                continue
            s, why = self.score(eye, a, lands_on_bf, hand, hand_lands, opp_spell_on_stack, have_counter, top)
            s += self.rng.uniform(-0.15, 0.15)
            out.append((s, a, why))
        out.sort(key=lambda x: -x[0])
        return out

    def score(self, eye, a, lands, hand, hand_lands, opp_spell, have_counter, top):
        me = eye.me
        P = self.p
        o = a.obj
        d = o.d
        tags = tags_of(d)
        timing_main = eye.my_turn and eye.step in ("main1", "main2") and not eye.stack
        if a.kind == "land":
            s = 100.0
            produced = set()
            for l in eye.lands(me):
                for ab in l.d.abilities:
                    if ab.kind == "mana":
                        for op in ab.mana:
                            produced |= set(op)
                for sub in l.d.subtypes:
                    produced |= {"plains": {"W"}, "island": {"U"}, "swamp": {"B"}, "mountain": {"R"}, "forest": {"G"}}.get(sub, set())
            mine = set()
            for ab in d.abilities:
                if ab.kind == "mana":
                    for op in ab.mana:
                        mine |= set(op) if op != "CMD" else set(me.identity)
            for sub in d.subtypes:
                mine |= {"plains": {"W"}, "island": {"U"}, "swamp": {"B"}, "mountain": {"R"}, "forest": {"G"}}.get(sub, set())
            needed = set()
            for h in hand:
                for c in "WUBRG":
                    if h.d.cost.pips.get(c) or any(c in x for x in h.d.cost.hybrid):
                        needed.add(c)
            new = (mine & needed) - produced
            s += 4 * len(new) + len(mine - produced)
            tapped = any(ab.static and ab.static.kind in ("etb_tapped", "etb_tapped_unless") for ab in d.abilities)
            cheap_play = any(h.d.cmc <= lands + 1 and "land" not in h.d.types for h in hand)
            if tapped:
                s -= 3 if cheap_play else -1
            why = "Play a land every turn: more mana means bigger plays." + (
                f" This one adds the missing color(s): {', '.join(sorted(new))}." if new else "")
            return s, why
        if a.kind == "cast":
            return self.score_cast(eye, a, tags, lands, hand, opp_spell, have_counter, top)
        if a.kind == "activate":
            return self.score_activate(eye, a, tags, lands)
        return 0.0, ""

    def score_cast(self, eye, a, tags, lands, hand, opp_spell, have_counter, top):
        o, P = a.obj, self.p
        d = o.d
        me = eye.me
        cmc = d.cmc
        early = lands <= 5
        partial_pen = 0.0
        if a.dead:
            partial_pen = 12.0
        elif a.partial:
            partial_pen = 0.5 if "creature" in tags else 1.5
        step_main = eye.my_turn and eye.step in ("main1", "main2") and not eye.stack
        instant_speed = "instant" in d.types or "flash" in d.keywords
        s, why = 0.0, ""
        if "counter" in tags:
            if opp_spell and top is not None:
                v = def_value(top.src.d)
                s = (4 + v + top.src.d.cmc) * (1.4 if P_hold(self) else 0.9)
                if top.src.d.cmc <= 1 or "land" in top.src.d.types:
                    s = -3
                why = f"Counter {top.src.name} before it resolves - it's worth spending a counterspell on."
            else:
                s, why = -5, "Counterspells are best held until an opponent casts something."
            return s - partial_pen, why
        if opp_spell:
            if "removal" in tags and instant_speed and top is not None and top.ctrl is not me:
                s, why = -1, ""
            else:
                return -5, ""
        if "ramp" in tags and "land" not in tags:
            base = 15 - 1.6 * lands
            s = max(1.0, base) * P["ramp"] + (3 if cmc <= 2 else 0)
            why = "Ramp: extra mana now means casting your big spells sooner."
        elif "creature" in tags:
            s = 3.5 + def_value(d) * 0.75 + (2 if cmc <= max(2, lands - 1) else 0)
            why = "Develop your board with a creature; efficient use of your mana."
            if o.is_commander:
                s += 4
                why = "Your commander is your best card: cast it as soon as you can (tax grows by {2} each time it's recast)."
        elif "pw" in tags:
            s, why = 12 + d.cmc, "Planeswalkers generate value every turn; protect it with blockers."
        elif "sweeper" in tags:
            mine = eye.board_value(me)
            theirs = sum(eye.board_value(q) for q in eye.opponents)
            ncreat = sum(len(eye.creatures(q)) for q in eye.opponents)
            s = (theirs - 1.4 * mine) * P["sweep"] * 0.7 - (4 if ncreat < 3 else 0)
            why = "A sweeper is strong when opponents' boards are bigger than yours."
        elif "removal" in tags:
            tgt = self.best_enemy_targets(eye)
            tv = tgt[0][0] if tgt else 0
            s = (tv * 0.9 if tv >= 5 else tv * 0.3) * P["removal"] + (1 if cmc <= 2 else 0)
            why = f"Removal: deal with the biggest threat on the table ({tgt[0][1].name})." if tgt else ""
            if instant_speed and not eye.my_turn and eye.step not in ("end_step", "declare_attackers", "declare_blockers"):
                s -= 6
            if instant_speed and eye.my_turn and eye.step in ("main1",) and tv < 8:
                s -= 2
        elif "draw" in tags:
            s = (6 if len(hand) <= 3 else 3) + (1.5 if lands >= 4 else -1)
            why = "Card advantage: draw more gas while you have spare mana."
            if instant_speed and eye.my_turn and eye.step in ("main1", "main2"):
                s -= 2 if P["hold"] else 0
        elif "anthem" in tags or "equipment" in tags or "aura" in tags or "token" in tags:
            n = len(eye.creatures(me))
            s = 3 + def_value(d) * 0.3 + min(n, 6) * (0.6 if "anthem" in tags or "equipment" in tags else 0.2)
            if "aura" in tags and n == 0:
                s = -3
            why = "Strengthens your board."
        elif "trick" in tags or "life" in tags:
            s = -2 if not (eye.step in ("declare_blockers",)) else 3
            why = "Combat tricks are best used during combat."
        else:
            s = 2 + cmc * 0.6
            why = "Uses your mana productively."
        if P["hold"] and have_counter and eye.my_turn and "counter" not in tags:
            spare = eye.mana_available() - cmc
            if spare < 2 and cmc >= 2 and "ramp" not in tags:
                s -= 3
        if not (eye.my_turn and eye.step in ("main1", "main2") and not eye.stack) and not instant_speed:
            s = -5
        if eye.my_turn and eye.step == "main1" and "creature" in tags and "haste" not in d.keywords and not o.is_commander \
                and eye.round_no() >= 3 and self.persona not in ("aggro", "tokens"):
            s -= 3.5       # hide information: cast creatures after combat
        # efficiency: bigger spells first when affordable
        s += cmc * 0.35
        return s - partial_pen, why

    def score_activate(self, eye, a, tags, lands):
        o = a.obj
        ab = o.d.abilities[a.idx]
        key = (o.id, a.idx, eye.turn)
        ops = {e.op for e in ab.effects}
        c = ab.cost
        if a.partial:
            return -5, ""
        if self.used[key] >= (1 if ab.cost.loyalty is None else 1):
            if not (ops & {"token", "draw"}) or self.used[key] >= 3:
                return -5, ""
        me = eye.me
        if ab.equip:
            mine = eye.creatures(me)
            attached = {x.attached_to.id for x in eye.board(me) if x.attached_to is not None}
            free = [x for x in mine if x.id not in attached and not o.attached_to]
            if o.attached_to is not None and o.attached_to.zone == "battlefield":
                return -3, ""
            if not free:
                return -3, ""
            return 5.5, "Equip your best creature to make attacks stronger."
        if "search" in ops and c.sac_self:
            return (9 if lands < 6 else 2), "Fetching a land thins your deck and fixes your mana."
        if c.loyalty is not None:
            s = 8 + (1 if c.loyalty > 0 else 0)
            if ops & HARM and c.loyalty < 0:
                tgts = self.best_enemy_targets(eye)
                s = 9 if tgts and tgts[0][0] > 6 else 4
            return s, "Use a planeswalker ability each turn (only once per turn, at sorcery speed)."
        if "cycle" in ops:
            hl = sum(1 for h in eye.my_hand() if "land" in h.d.types)
            return (3 if lands >= 6 and hl == 0 else -2), ""
        if "mana" in ops:
            return -4, ""
        if ops & {"token", "draw", "addcounter", "scry", "search"}:
            end_or_main = eye.step in ("main2", "end_step") or (not eye.my_turn and eye.step == "end_step")
            return (4.2 if end_or_main else 1.2), "Put spare mana to work with this ability."
        if ops & HARM:
            tgts = self.best_enemy_targets(eye)
            return (3.5 if tgts and tgts[0][0] > 5 else 0.5), "Use this ability on the best target."
        if "pump" in ops:
            return (3 if eye.step == "declare_blockers" else -2), ""
        return 1.0, ""


def P_hold(planner: Planner) -> bool:
    return bool(planner.p["hold"])


class TableAI(Agent):
    """One AI seat."""

    def __init__(self, seed=None, delay: float = 0.0, persona: str = None):
        self.rng = random.Random(seed)
        self.delay = delay
        self.persona_override = persona
        self.planner = None
        self.grudge: Counter = Counter()      # who hurt me
        self.last_target: dict = {}
        self.name = "AI"

    def _pl(self, p) -> Planner:
        persona = self.persona_override or p.archetype or "midrange"
        if self.planner is None or self.planner.persona != persona:
            self.planner = Planner(persona, self.rng)
        return self.planner

    async def _think(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        else:
            await asyncio.sleep(0)

    # ------------------------------------------------------------ priority
    async def act(self, game, p, legal):
        await self._think()
        eye = Eye(game, p)
        pl = self._pl(p)
        stack = eye.stack
        pass_act = legal[0]
        if stack and stack[-1].ctrl is p:
            return pass_act
        ranked = pl.rank(eye, legal, game)
        if not ranked:
            return pass_act
        # when it's not our turn only react at sensible moments
        if not eye.my_turn:
            threshold = 4.0
            if eye.step == "end_step":
                threshold = 3.0
        else:
            threshold = 0.5
            if eye.step == "end_step":
                threshold = 3.0
        if stack and stack[-1].ctrl is not p:
            threshold = 5.0
        # facing lethal / big attack: spend removal on the attacker
        if eye.step in ("declare_attackers", "declare_blockers") and not eye.my_turn:
            incoming = sum(eye.power(o) for o in game.battlefield if game.attackers.get(o.id) is p)
            if incoming >= p.life - 4:
                threshold = 0.0
        s, a, why = ranked[0]
        if s >= threshold:
            if a.kind == "activate":
                pl.used[(a.obj.id, a.idx, eye.turn)] += 1
            return a
        return pass_act

    # ------------------------------------------------------------ mulligan
    async def mulligan(self, game, p):
        eye = Eye(game, p)
        hand = eye.my_hand()
        lands = sum(1 for o in hand if "land" in o.d.types)
        cheap = sum(1 for o in hand if "land" not in o.d.types and o.d.cmc <= 3)
        if p.mulligans >= 3:
            return True
        if len(hand) == 7:
            return 3 <= lands <= 5 or (lands == 2 and cheap >= 3) or (lands == 6 and cheap >= 1)
        return lands >= 2 and lands <= 5

    # ------------------------------------------------------------ attacks
    async def declare_attackers(self, game, p, cands, opps):
        await self._think()
        eye = Eye(game, p)
        pl = self._pl(p)
        P = pl.p
        out: dict = {}
        # how much do I need to keep home to survive the crack-back?
        my_def = sorted(cands, key=lambda o: -eye.value(o))
        def_home: set = set()
        threat = max((eye.potential_damage_next_turn(q) for q in opps), default=0)
        pressure = threat / max(1, p.life)
        untapped_others = [o for o in eye.creatures(p) if o not in cands and not o.tapped]
        need_home = 0
        if pressure > 0.7:
            need_home = 2
        elif pressure > 0.4:
            need_home = 1
        if P["aggr"] >= 0.85:
            need_home = max(0, need_home - 1)
        need_home = max(0, need_home - len(untapped_others))
        for o in sorted(cands, key=lambda o: eye.value(o) - eye.power(o))[:need_home]:
            def_home.add(o.id)
        target_player = self._pick_defender(eye, p, opps, [o for o in cands if o.id not in def_home])
        for o in cands:
            if o.id in def_home:
                continue
            dfn = target_player
            # evasive creatures may pick the best different victim
            if eye.power(o) <= 0:
                continue
            if self._safe_to_attack(eye, o, dfn, P, len(cands)):
                out[o] = dfn
        return out

    def _pick_defender(self, eye, p, opps, attackers):
        total = sum(eye.power(o) for o in attackers)
        best, bs = None, -1e9
        for q in opps:
            blockers = [b for b in eye.creatures(q) if not b.tapped]
            absorb = sum(eye.power(b) + eye.toughness(b) for b in blockers) * 0.5
            lethal = total >= eye.life(q) + 0 and not blockers
            s = 0.0
            s += 3.0 * (total - absorb) / max(6, eye.life(q))          # how much damage gets through
            s += 25 if lethal else 0
            s += 0.8 * self.grudge[q.idx]                                  # revenge
            s += 0.25 * eye.threat_to(q)                                   # the table's biggest threat
            s += (18 - eye.life(q)) * 0.12                                 # kill the weak
            for c in eye.commander_dangers(q):
                pass
            for oc in eye.command_zone(p) + [x for x in eye.board(p) if x.is_commander]:
                if eye.cmd_damage(q, oc) > 0:
                    s += 0.15 * eye.cmd_damage(q, oc)
            s += self.rng.uniform(0, 0.8)
            if s > bs:
                best, bs = q, s
        return best

    def _safe_to_attack(self, eye, o, dfn, P, n_attackers) -> bool:
        if eye.has(o, "vigilance"):
            return True
        blockers = [b for b in eye.creatures(dfn) if not b.tapped and eye.can_block_legal(b, o)]
        if not blockers:
            return True
        my_p, my_t = eye.power(o), eye.toughness(o)
        deadly = [b for b in blockers if (eye.power(b) >= my_t or eye.has(b, "deathtouch"))]
        if not deadly:
            return True
        killers_survive = [b for b in deadly if eye.toughness(b) > my_p and not eye.has(o, "deathtouch")]
        if eye.has(o, "indestructible"):
            return True
        if killers_survive:
            return self.rng.random() < (P["aggr"] - 0.7) * 0.8 and eye.value(o) < 5     # suicide only if cheap & aggressive
        # even trade at worst
        worst = max(deadly, key=lambda b: eye.value(b))
        if eye.value(o) <= eye.value(worst) + 0.5:
            return True
        return self.rng.random() < P["aggr"] * 0.5

    # ------------------------------------------------------------ blocks
    async def declare_blockers(self, game, p, attackers, blockers):
        await self._think()
        eye = Eye(game, p)
        P = self._pl(p).p
        for a in attackers:
            self.grudge[a.controller.idx] += 1
        out: dict = {}
        used: set = set()
        incoming = sum(eye.power(a) for a in attackers)
        life = p.life
        in_danger = incoming >= life - P["safe_life"] * 0.3 or life - incoming <= 5
        cmd_must = [a for a in attackers if a.is_commander and p.cmd_damage[a.id] + eye.power(a) >= 18]
        ordered = sorted(attackers, key=lambda a: -eye.power(a))
        for a in ordered:
            avail = [b for b in blockers if b.id not in used and game.can_block(b, a)]
            if not avail:
                continue
            if eye.has(a, "menace"):
                if len(avail) >= 2 and (in_danger or a in cmd_must):
                    ch = sorted(avail, key=lambda b: eye.value(b))[:2]
                    for b in ch:
                        out[b] = a
                        used.add(b.id)
                continue
            kill = [b for b in avail if eye.power(b) >= eye.toughness(a) or eye.has(b, "deathtouch")]
            survive = [b for b in avail if eye.toughness(b) > eye.power(a) and not eye.has(a, "deathtouch")]
            good = [b for b in kill if b in survive]
            pick = None
            if good:
                pick = min(good, key=lambda b: eye.value(b))
            elif kill:
                trade = [b for b in kill if eye.value(b) <= eye.value(a) + 0.5]
                if trade:
                    pick = min(trade, key=lambda b: eye.value(b))
            if pick is None and (in_danger or a in cmd_must):
                if survive:
                    pick = min(survive, key=lambda b: eye.value(b))
                else:
                    pick = min(avail, key=lambda b: eye.value(b))
                    if eye.power(a) < 3 and not a in cmd_must and life - incoming > 5:
                        pick = None
            if pick is not None:
                out[pick] = a
                used.add(pick.id)
                incoming -= eye.power(a)
                in_danger = incoming >= life - P["safe_life"] * 0.3 or life - incoming <= 5
        return out

    # ------------------------------------------------------------ choices
    async def choose(self, game, p, ch: Choice):
        await self._think()
        eye = Eye(game, p)
        pl = self._pl(p)
        k = ch.kind
        opts = ch.options
        if k == "yesno":
            pr = ch.prompt.lower()
            if "pay" in pr and "life" in pr:
                return [p.life > 18]
            return [True]
        if k == "targets":
            return self._pick_targets(eye, pl, ch)
        if k == "mode":
            return self._pick_mode(eye, pl, ch)
        if k == "discard":
            keep = lambda o: self._keep_value(eye, o)
            return sorted(opts, key=keep)[:ch.min]
        if k == "sacrifice":
            return [min(opts, key=lambda o: eye.value(o))]
        if k == "scry":
            lands = eye.my_lands_total() + sum(1 for o in eye.my_hand() if "land" in o.d.types)
            bottom = []
            for o in opts:
                if "land" in o.d.types and lands >= 6:
                    bottom.append(o)
                elif "land" not in o.d.types and lands < 3 and o.d.cmc >= 4:
                    bottom.append(o)
            return bottom[:ch.max]
        if k == "search":
            return self._pick_search(eye, ch)
        if k == "x":
            return [max(opts)]
        if k == "other":
            need = Counter()
            for h in eye.my_hand():
                for c, n in h.d.cost.pips.items():
                    need[c] += n
            return [max(opts, key=lambda c: need.get(c, 0))]
        return list(ch.default or opts[:ch.min])

    def _keep_value(self, eye, o):
        d = o.d
        lands = eye.my_lands_total()
        hand_lands = sum(1 for x in eye.my_hand() if "land" in x.d.types)
        if "land" in d.types:
            return 20 if lands + hand_lands <= 5 else 1
        return def_value(d) + (3 if d.cmc <= lands + 1 else -1 * (d.cmc - lands - 1))

    def _pick_search(self, eye, ch):
        opts = ch.options
        me = eye.me
        lands = [o for o in opts if "land" in o.d.types]
        if lands and len(lands) == len(opts):
            have = Counter()
            for l in eye.lands(me):
                for sub in l.d.subtypes:
                    have[sub] += 1
            need = Counter()
            for h in eye.my_hand():
                for c, n in h.d.cost.pips.items():
                    need[{"W": "plains", "U": "island", "B": "swamp", "R": "mountain", "G": "forest"}.get(c, "")] += n
            ranked = sorted(lands, key=lambda o: -(max((need[s] - have[s] for s in o.d.subtypes), default=0)
                                                     + 0.3 * len(o.d.subtypes)))
            return ranked[:ch.max]
        return sorted(opts, key=lambda o: -def_value(o.d))[:ch.max]

    def _pick_mode(self, eye, pl, ch):
        # choose the first listed mode that does something sensible given the board
        labels = [l.lower() for l in ch.labels]
        scores = []
        threat = pl.best_enemy_targets(eye)
        tv = threat[0][0] if threat else 0
        for i, l in zip(ch.options, labels):
            s = 0
            if any(w in l for w in ("destroy", "exile", "damage", "counter")):
                s += tv
            if "draw" in l:
                s += 5
            if "token" in l:
                s += 4
            if "gain_life" in l:
                s += 1
            scores.append((s, i))
        scores.sort(key=lambda x: -x[0])
        n = max(ch.min, 1)
        return [i for _, i in scores[:n]]

    def _pick_targets(self, eye, pl, ch):
        spec = ch.info.get("spec")
        ops = ch.info.get("ops", set())
        src = ch.source
        me = eye.me
        cands = ch.options
        n = ch.max
        harmful = bool(ops & HARM)
        if "aura" in ops or (src is not None and "aura" in src.d.subtypes):
            harmful = any(w in (src.d.text or "").lower() for w in ("gets -", "can't attack", "doesn't untap", "tap enchanted"))
        if spec is not None and spec.kind == "spell":
            return [max(cands, key=lambda it: def_value(it.src.d))][:n]
        if spec is not None and spec.kind == "gycard":
            mine = [c for c in cands if c.owner is me]
            pool = mine or cands
            return [max(pool, key=lambda o: def_value(o.d))][:n]
        scored = []
        dmg = None
        for c in cands:
            if isinstance(c, Player):
                if harmful:
                    s = 2.0 + (30 - c.life) * 0.25 + eye.threat_to(c) * 0.1
                    if c is me:
                        s = -99
                    if "damage" in ops and src is not None:
                        pass
                else:
                    s = 5 if c is me else -50
            else:
                v = eye.value(c)
                mine = c.controller is me
                if harmful:
                    s = -99 if mine else v
                    if "damage" in ops and src is not None and isinstance(c, Obj) and eye.is_creature(c):
                        amt = self._dmg_amount(src)
                        s += 3 if amt is not None and amt >= eye.toughness(c) - c.damage else -4
                    if "tap" in ops:
                        s = v if not mine else -99
                else:
                    s = (v + (3 if eye.is_creature(c) and not c.tapped else 0)) if mine else -99
                    if c.zone == "battlefield" and "creature" in c.d.types and "equipment" in (src.d.subtypes if src else ()):
                        s += 1
            scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        picks = [c for s, c in scored if s > -90][:n]
        if len(picks) < ch.min:
            picks = [c for s, c in scored][:ch.min]
        return picks

    @staticmethod
    def _dmg_amount(src):
        for a in src.d.abilities:
            for e in a.effects:
                if e.op == "damage" and isinstance(e.a.get("amount"), int):
                    return e.a["amount"]
        return None
