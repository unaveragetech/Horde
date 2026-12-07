"""Legal-action generation, mana payment, casting, activation (CR 601-602, 305, 117)."""
from __future__ import annotations

from collections import Counter
from typing import Optional

from .abilities import Effect, Filter
from .cards import ManaCost, ManaSource, plan_payment
from .state import Action, Choice, IllegalAction, Obj, Player, StackItem

BASIC_COLOR = {"plains": "W", "island": "U", "swamp": "B", "mountain": "R", "forest": "G"}
MAIN = ("main1", "main2")


class ActionsMixin:
    # ------------------------------------------------------------ timing
    def can_sorcery(self, p: Player) -> bool:
        return self.active is p and self.step in MAIN and not self.stack and not self.pending

    # ------------------------------------------------------------ mana
    def mana_abilities(self, o: Obj) -> list:
        res = []
        for i, ab in enumerate(o.d.abilities):
            if ab.kind == "mana":
                res.append((i, ab.cost, ab.mana))
        if not res and "land" in o.d.types:
            from .abilities import ActCost
            opts = sorted(BASIC_COLOR[s] for s in o.d.subtypes if s in BASIC_COLOR)
            if o.d.name == "Wastes":
                opts = ["C"]
            if opts:
                res.append((-1, ActCost(tap=True), opts))
        return res

    def _has_haste(self, o):
        return self.has_kw(o, "haste")

    def summoning_sick(self, o: Obj) -> bool:
        """CR 302.6: a creature can't attack or use {T} abilities unless its controller has
        controlled it continuously since their most recent turn began (or it has haste)."""
        return ("creature" in self.types_of(o) and not self._has_haste(o)
                and o.entered_turn >= o.controller.turn_start)

    def mana_sources(self, p: Player) -> list:
        out = []
        for o in self.battlefield:
            if o.controller is not p:
                continue
            for idx, cost, opts in self.mana_abilities(o):
                if cost is None or not cost.mana.is_free():
                    continue
                if cost.tap and (o.tapped or self.summoning_sick(o)):
                    continue
                if cost.life and p.life <= cost.life:
                    continue
                if cost.discard or cost.sac_filter or cost.loyalty is not None:
                    continue
                real = []
                for op in opts:
                    if op == "CMD":
                        real += sorted(p.identity) or ["C"]
                    else:
                        real.append(op)
                out.append(ManaSource(o, real, idx, cost.life, cost.sac_self))
        return out

    def spell_cost(self, p: Player, o: Obj, zone: str) -> ManaCost:
        cost = o.d.cost
        extra = 0
        if zone == "command":
            extra += 2 * p.cmd_casts[o.id]
        if zone == "graveyard":
            fb = next((a for a in o.d.abilities if a.kind == "keyword" and a.keyword == "flashback" and a.cost), None)
            if fb is not None:
                cost = fb.cost.mana
        red = 0
        for ab in o.d.abilities:
            st = ab.static
            if ab.kind == "static" and st and st.kind == "cost_reduce_self" and (st.cnd is None or self.cond_ok(o, st.cnd)):
                red += st.n
        for src in self.battlefield:
            for ab in src.d.abilities:
                st = ab.static
                if ab.kind != "static" or not st:
                    continue
                if st.kind == "cost_reduce" and src.controller is p and self._spell_match(st.filt, o):
                    red += st.n
                elif st.kind == "cost_tax" and (st.scope == "each" or src.controller is not p) \
                        and self._spell_match(st.filt, o):
                    red -= st.n
        c = cost.plus_generic(extra - red) if (extra - red) else cost
        if extra - red < 0 and cost.generic + extra - red < 0:
            c = cost.plus_generic(-cost.generic)
        return c

    @staticmethod
    def _spell_match(f, o) -> bool:
        d = o.d
        return ((not f.types or bool(d.types & f.types)) and not (f.nontypes & d.types)
                and (not f.subtypes or bool(d.subtypes & f.subtypes))
                and (not f.colors or bool(set(d.colors) & f.colors)))

    def affordable(self, p: Player, cost: ManaCost, x: int = 0, sources=None, extra_life=0):
        sources = self.mana_sources(p) if sources is None else sources
        return plan_payment(cost, x, sources, p.pool, max(0, p.life - 1))

    def max_x(self, p: Player, cost: ManaCost, sources=None) -> int:
        sources = self.mana_sources(p) if sources is None else sources
        best = -1
        for x in range(0, 30):
            if plan_payment(cost, x, sources, p.pool, max(0, p.life - 1)):
                best = x
            else:
                break
        return best

    def _spend_pool(self, p: Player, cost: ManaCost, x: int):
        pool = p.pool
        for c, n in cost.pips.items():
            k = min(n, pool[c])
            pool[c] -= k
        generic = cost.generic + cost.x * x
        for a, b in cost.hybrid:
            if a == "2":
                if pool[b] > 0:
                    pool[b] -= 1
                else:
                    generic += 2
            else:
                pick = a if pool[a] > 0 else b
                pool[pick] -= 1
        for c in cost.phyrexian:
            if pool[c] > 0:
                pool[c] -= 1
            else:
                p.life -= 2
        order = ["C"] + sorted([k for k in pool if k != "C"], key=lambda k: -pool[k])
        for k in order:
            take = min(generic, pool[k])
            pool[k] -= take
            generic -= take
        for k in [k for k, v in pool.items() if v <= 0]:
            del pool[k]

    def _execute_payment(self, p: Player, plan, cost: ManaCost, x: int):
        assign, _, phy_life = plan
        for src, opt in assign:
            o = src.obj
            if src.life:
                p.life -= src.life
            ab_cost = None
            for idx, c, _o in self.mana_abilities(o):
                if idx == src.ability_idx:
                    ab_cost = c
            if ab_cost and ab_cost.tap:
                o.tapped = True
            for ch in opt:
                p.pool[ch] += 1
            if src.sac:
                self.move(o, "graveyard")
            self.emit("tapped", obj=o, player=p)
        if phy_life:
            pass
        self._spend_pool(p, cost, x)
        self.invalidate()

    # ------------------------------------------------------------ targets
    def can_target(self, t, ctrl: Player, src: Obj) -> bool:
        if isinstance(t, Player):
            return not t.lost
        if isinstance(t, StackItem):
            return True
        o = t
        if o.controller is not ctrl and self.has_kw(o, "hexproof"):
            return False
        if self.has_kw(o, "shroud"):
            return False
        if src is not None and self.protected_from(o, src):
            return False
        return True

    def legal_targets(self, spec, ctrl: Player, src: Obj) -> list:
        out = []
        k = spec.kind
        if k in ("player", "any"):
            for q in self.alive:
                if spec.kind == "player" and spec.players == "opp" and q is ctrl:
                    continue
                if spec.kind == "player" and spec.players == "you" and q is not ctrl:
                    continue
                out.append(q)
        if k in ("obj", "any"):
            for o in self.battlefield:
                if k == "any":
                    if not (self.types_of(o) & {"creature", "planeswalker", "battle"}):
                        continue
                elif not spec.filt.matches(self, o, ctrl, src):
                    continue
                if self.can_target(o, ctrl, src):
                    out.append(o)
        if k == "spell":
            for it in self.stack:
                if it.kind != "spell" or it.src is src:
                    continue
                f = spec.filt
                if f.types and not (it.src.d.types & f.types):
                    continue
                if f.nontypes & it.src.d.types:
                    continue
                if f.cmc_min is not None and it.src.d.cmc < f.cmc_min:
                    continue
                if f.cmc_max is not None and it.src.d.cmc > f.cmc_max:
                    continue
                out.append(it)
        if k == "gycard":
            for q in self.alive:
                if spec.players == "you" and q is not ctrl:
                    continue
                for o in q.graveyard:
                    if spec.filt.matches(self, o, ctrl, src) or (spec.filt.types == {"permanent"} and True):
                        if spec.filt.types and "permanent" not in spec.filt.types and not (o.d.types & spec.filt.types):
                            continue
                        out.append(o)
        return out

    def _specs_satisfiable(self, specs, ctrl, src) -> bool:
        for s in specs:
            if s.up_to:
                continue
            if len(self.legal_targets(s, ctrl, src)) < 1:
                return False
        return True

    async def _pick_targets(self, specs, ctrl: Player, src: Obj, effects=None) -> Optional[list]:
        chosen = []
        for i, s in enumerate(specs):
            ops = {e.op for e in (effects or []) if i in (e.a.get("tgt"), e.a.get("a"), e.a.get("b"))
                   and not (e.a.get("tgt") is None and i not in (e.a.get("a"), e.a.get("b")))}
            cands = self.legal_targets(s, ctrl, src)
            if not cands and not s.up_to:
                return None
            labels = [getattr(c, "name", None) or getattr(getattr(c, "src", None), "name", "?") for c in cands]
            lo = 0 if s.up_to else min(s.count, len(cands))
            hi = min(s.count, len(cands))
            ch = Choice("targets", f"Choose target(s): {s.desc or s.kind}", cands, labels, lo, hi, src,
                        info={"spec": s, "ops": ops})
            chosen.append(await self.choose(ctrl, ch) if cands else [])
        return chosen

    async def _choose_ability_targets(self, item: StackItem) -> bool:
        if item.parts:
            return True
        if not item.specs:
            item.targets = []
            return True
        t = await self._pick_targets(item.specs, item.ctrl, item.src, item.effects)
        if t is None:
            return False
        item.targets = t
        await self._ward_triggers(item)
        return True

    async def _ward_triggers(self, item: StackItem):
        for lst in (item.targets if not item.parts else [x for p in item.parts for x in p[2]]):
            for t in lst:
                if isinstance(t, Obj) and t.controller is not item.ctrl:
                    for ab in t.d.abilities:
                        if ab.keyword == "ward" and ab.static:
                            w = StackItem(self._new_stack_id(), "ability", t, t.controller, ab,
                                          [Effect("ward", {"n": ab.static.n, "target_item": item})], [], [],
                                          text=f"Ward {ab.static.n}")
                            self.stack.append(w)
                            self.say(f"Ward triggers on {t.name}.", "trigger")

    # ------------------------------------------------------------ legal actions
    def _partial(self, o: Obj) -> bool:
        return any((not a.complete) and a.kind in ("spell", "triggered", "activated", "static")
                   for a in o.d.abilities)

    def _dead(self, o: Obj) -> bool:
        """An instant/sorcery whose effects the engine can't execute at all."""
        d = o.d
        if "instant" in d.types or "sorcery" in d.types:
            sp = [a for a in d.abilities if a.kind == "spell"]
            return not sp or all(not a.effects and not any(m[0] for m in a.modes) for a in sp)
        return False

    def can_cast(self, p: Player, o: Obj, zone: str, sources=None) -> bool:
        d = o.d
        if "land" in d.types:
            return False
        if "instant" not in d.types and not self.has_kw(o, "flash") and not self.can_sorcery(p):
            return False
        if p.lost:
            return False
        sp = next((a for a in d.abilities if a.kind == "spell"), None)
        cost = self.spell_cost(p, o, zone)
        if not self.affordable(p, cost, 0, sources):
            return False
        if sp and sp.cost is not None:
            c = sp.cost
            if c.sac_filter is not None and not any(x.controller is p and c.sac_filter.matches(self, x, p, o)
                                                   for x in self.battlefield):
                return False
            if c.discard and len([h for h in p.hand if h is not o]) < c.discard:
                return False
            if c.life and p.life <= c.life:
                return False
        if sp:
            if sp.modes:
                if not any(self._specs_satisfiable(m[1], p, o) for m in sp.modes):
                    return False
            elif not self._specs_satisfiable(sp.targets, p, o):
                return False
        for a in d.abilities:
            if a.aura is not None and "aura" in d.subtypes:
                spec = self._aura_spec(a)
                if not self.legal_targets(spec, p, o):
                    return False
        return True

    def _aura_spec(self, a):
        from .abilities import TargetSpec
        return TargetSpec(kind="obj", filt=a.aura, desc="enchant")

    def can_activate(self, p: Player, o: Obj, idx: int, sources=None):
        ab = o.d.abilities[idx]
        c = ab.cost
        if (c.mana.is_free() and not (c.tap or c.sac_self or c.sac_filter or c.life or c.discard
                                      or c.loyalty is not None or c.exile_self)
                and not any(e.op == "cycle" for e in ab.effects)):
            return False, "ability has no usable cost"
        if ab.zone == "battlefield":
            if o.zone != "battlefield" or o.controller is not p:
                return False, "not on battlefield"
        else:
            if o.zone != ab.zone or o.owner is not p:
                return False, "not in the right zone"
        if ab.sorcery and not self.can_sorcery(p):
            return False, "sorcery speed only"
        if getattr(ab, "icnd", None) is not None and not self.cond_ok(o, ab.icnd):
            return False, "its activation condition isn't met"
        if ab.own_turn and self.active is not p:
            return False, "only during your turn"
        if ab.once_turn and (o.id, idx) in getattr(self, "act_used", ()):
            return False, "only once each turn"
        if c.tap and (o.tapped or self.summoning_sick(o)):
            return False, "tapped or summoning sick"
        if c.loyalty is not None:
            if o.used_loyalty or not self.can_sorcery(p):
                return False, "loyalty abilities: once per turn at sorcery speed"
            if o.counters["loyalty"] + c.loyalty < 0:
                return False, "not enough loyalty"
        if c.life and p.life <= c.life:
            return False, "not enough life"
        if c.discard and len(p.hand) < c.discard + (1 if ab.zone == "hand" else 0):
            return False, "nothing to discard"
        if c.sac_filter is not None and not any(c.sac_filter.matches(self, x, p, o) and x.controller is p
                                                 for x in self.battlefield):
            return False, "nothing to sacrifice"
        if not self.affordable(p, c.mana, 0, sources):
            return False, "can't pay mana"
        if ab.targets and not self._specs_satisfiable(ab.targets, p, o):
            return False, "no legal targets"
        return True, ""

    def legal_actions(self, p: Player) -> list:
        acts = [Action("pass", label="Pass priority")]
        if p.lost or self.over:
            return acts
        self.invalidate()
        sources = self.mana_sources(p)
        if self.can_sorcery(p) and p.land_drops < 1:
            seen = set()
            for o in p.hand:
                if "land" in o.d.types and o.d.name not in seen:
                    acts.append(Action("land", o, label=f"Play {o.name}", zone="hand"))
                    seen.add(o.d.name)
        seen_cast = set()
        for o in list(p.hand):
            key = o.d.name
            if key in seen_cast:
                continue
            if not self._dead(o) and self.can_cast(p, o, "hand", sources):
                seen_cast.add(key)
                acts.append(Action("cast", o, label=f"Cast {o.name} {o.d.cost}", zone="hand",
                                   partial=self._partial(o), dead=self._dead(o)))
        for o in p.graveyard:
            if o.d.types & {"instant", "sorcery"} and any(a.kind == "keyword" and a.keyword == "flashback" and a.cost for a in o.d.abilities) \
                    and not self._dead(o) and self.can_cast(p, o, "graveyard", sources):
                acts.append(Action("cast", o, label=f"Flashback {o.name} ({self.spell_cost(p, o, 'graveyard')})",
                                   zone="graveyard", partial=self._partial(o)))
        for o in p.command:
            if self.can_cast(p, o, "command", sources):
                tax = 2 * p.cmd_casts[o.id]
                acts.append(Action("cast", o, label=f"Cast commander {o.name} ({self.spell_cost(p, o, 'command')}"
                                   f"{', +' + str(tax) + ' tax' if tax else ''})", zone="command",
                                   partial=self._partial(o)))
        for o in self.battlefield + list(p.hand):
            if (o.controller is not p and o.owner is not p):
                continue
            for i, ab in enumerate(o.d.abilities):
                if ab.kind != "activated" or ab.cost is None:
                    continue
                if o.zone == "hand" and o in seen_cast and False:
                    continue
                ok, _ = self.can_activate(p, o, i, sources)
                if ok:
                    acts.append(Action("activate", o, i, label=f"{o.name}: {self._short(ab.text, 90)}",
                                       zone=o.zone, partial=not ab.complete))
        return acts

    # ------------------------------------------------------------ performing
    async def perform(self, p: Player, a: Action):
        if a.kind == "land":
            await self.play_land(p, a.obj)
        elif a.kind == "cast":
            await self.cast_spell(p, a.obj, a.zone)
        elif a.kind == "activate":
            await self.activate(p, a.obj, a.idx)
        else:
            raise IllegalAction(f"Unknown action {a.kind}")

    async def play_land(self, p: Player, o: Obj):
        if o.zone != "hand" or o.owner is not p:
            raise IllegalAction("That card isn't in your hand.", "305.1")
        if not self.can_sorcery(p):
            raise IllegalAction("You can only play a land during your own main phase with an empty stack.", "305.1")
        if p.land_drops >= 1:
            raise IllegalAction("You've already played a land this turn.", "305.2")
        p.hand.remove(o)
        p.land_drops += 1
        self.say(f"{p.name} plays {o.name}.", "play")
        await self.enter(o, p)

    async def enter(self, o: Obj, controller: Player = None, tapped: bool = False, origin: str = ""):
        ctrl = controller or o.owner
        for ab in o.d.abilities:
            st = ab.static
            if ab.kind != "static" or st is None:
                continue
            if st.kind == "etb_tapped":
                tapped = True
            elif st.kind == "etb_tapped_unless":
                if not self._cond_untapped(st.cond, ctrl, o):
                    tapped = True
            elif st.kind == "shock":
                if ctrl.life > st.n and await self.ask_yes(ctrl, f"Pay {st.n} life to have {o.name} enter untapped?", o):
                    ctrl.life -= st.n
                    self.say(f"{ctrl.name} pays {st.n} life for {o.name}.")
                else:
                    tapped = True
        o.zone = origin or o.zone
        self.move(o, "battlefield", tapped=tapped, controller=ctrl)
        for ab in o.d.abilities:
            st = ab.static
            if ab.kind == "static" and st is not None and st.kind == "etb_counters":
                n = o.x_value if st.n == "X" else (st.n or 1)
                o.counters[st.cond or "+1/+1"] += n
                self.invalidate()
            if ab.kind == "static" and st is not None and st.kind == "saga":
                o.counters["lore"] = 1
                self.say(f"{o.name}: lore counter (1).")
                self.emit("chapter", obj=o, player=ctrl, n=1)

    def _cond_untapped(self, cond: str, ctrl: Player, o: Obj) -> bool:
        lands = [x for x in self.battlefield if x.controller is ctrl and "land" in x.d.types and x is not o]
        c = cond.rstrip(".")
        m = __import__("re").search(r"two or more other lands", c)
        if m:
            return len(lands) >= 2
        if "two or fewer other lands" in c:
            return len(lands) <= 2
        if "three or more other lands" in c:
            return len(lands) >= 3
        if "two or more opponents" in c:
            return len(self.opponents(ctrl)) >= 2
        if "basic land" in c:
            n = 2 if "two or more" in c else 1
            return sum(1 for x in lands if "basic" in x.d.supertypes) >= n
        names = [w for w in __import__("re").findall(r"plains|island|swamp|mountain|forest", c)]
        if names:
            return any(set(names) & x.d.subtypes for x in lands)
        return False

    async def cast_spell(self, p: Player, o: Obj, zone: str):
        d = o.d
        if not self.can_cast(p, o, zone):
            if "instant" not in d.types and not self.has_kw(o, "flash") and not self.can_sorcery(p):
                raise IllegalAction(f"{o.name} is a sorcery-speed spell: cast it in your own main phase with an empty stack.", "307.1 / 117.1a")
            raise IllegalAction(f"You can't cast {o.name} right now (cost, targets or timing).", "601.2")
        sp = next((a for a in d.abilities if a.kind == "spell"), None)
        cost = self.spell_cost(p, o, zone)
        sources = self.mana_sources(p)
        x = 0
        if cost.x:
            mx = self.max_x(p, cost, sources)
            ch = Choice("x", f"Choose X for {o.name}", list(range(0, mx + 1)), [str(i) for i in range(0, mx + 1)],
                        1, 1, o, [mx])
            x = (await self.choose(p, ch))[0]
        parts = []
        if sp and sp.modes:
            avail = [m for m in sp.modes if self._specs_satisfiable(m[1], p, o)]
            labels = [self._short(" ".join(self._mode_text(sp, m)), 100) for m in avail]
            idxs = list(range(len(avail)))
            lo = 1
            ch = Choice("mode", f"Choose mode(s) for {o.name}", idxs, labels, lo, min(sp.pick, len(avail)), o, [0])
            for i in sorted(await self.choose(p, ch)):
                eff, specs = avail[i]
                tg = await self._pick_targets(specs, p, o, eff)
                if tg is None:
                    raise IllegalAction("No legal targets for that mode.", "601.2c")
                parts.append((eff, specs, tg))
        elif sp:
            tg = await self._pick_targets(sp.targets, p, o, sp.effects) if sp.targets else []
            if tg is None:
                raise IllegalAction("No legal targets.", "601.2c")
            parts = [(sp.effects, sp.targets, tg)]
        aura_t = None
        for a in d.abilities:
            if a.aura is not None and "aura" in d.subtypes:
                spec = self._aura_spec(a)
                cands = self.legal_targets(spec, p, o)
                ch = Choice("targets", f"Choose what {o.name} enchants", cands, [c.name for c in cands], 1, 1, o,
                            info={"spec": spec, "ops": {"aura"}})
                aura_t = (await self.choose(p, ch))[0]
        o.kicked = False
        kab = next((a for a in d.abilities if a.kind == "keyword" and a.keyword == "kicker" and a.cost), None)
        if kab is not None and zone != "graveyard":
            kc = cost.plus(kab.cost.mana)
            if self.affordable(p, kc, x, sources) and await self.ask_yes(
                    p, f"Pay the kicker {kab.cost.mana} for {o.name}?", o):
                cost, o.kicked = kc, True
        plan = self.affordable(p, cost, x, sources)
        if plan is None:
            raise IllegalAction("You can't pay that cost.", "601.2h")
        o.flashed = zone == "graveyard"
        # --- commit: move to stack, pay costs (CR 601.2a-i)
        self._remove_from_zone_safe(o, zone)
        o.zone = "stack"
        o.x_value = x
        if zone == "command":
            p.cmd_casts[o.id] += 1
        self._execute_payment(p, plan, cost, x)
        if sp and sp.cost is not None:
            await self._pay_additional(p, o, sp.cost)
        p.spells_cast += 1
        item = StackItem(self._new_stack_id(), "spell", o, p, sp, [], [], [], x=x, text=d.name,
                         parts=parts, aura_target=aura_t)
        self.stack.append(item)
        tg_names = [getattr(t, "name", "") or getattr(getattr(t, "src", None), "name", "") for part in parts for lst in part[2] for t in lst]
        if aura_t is not None:
            tg_names.append(aura_t.name)
        self.say(f"{p.name} casts {o.name}" + (f" (X={x})" if cost.x else "") +
                 (f" targeting {', '.join(tg_names)}" if tg_names else "") + ".", "cast")
        self.invalidate()
        await self._ward_triggers(item)
        self.emit("cast", obj=o, player=p, item=item)

    async def _pay_additional(self, p: Player, o: Obj, c):
        """Additional costs of a spell (CR 601.2b/h): sacrifice, discard, life."""
        if c.life:
            p.life -= c.life
            self.say(f"{p.name} pays {c.life} life.")
        if c.sac_filter is not None:
            cands = [z for z in self.battlefield if z.controller is p and c.sac_filter.matches(self, z, p, o)]
            ch = Choice("sacrifice", f"Sacrifice a permanent to cast {o.name}", cands, [z.name for z in cands], 1, 1, o)
            z = (await self.choose(p, ch))[0]
            self.say(f"{p.name} sacrifices {z.name}.")
            self.move(z, "graveyard")
        if c.discard:
            pool = [h for h in p.hand if h is not o]
            ch = Choice("discard", f"Discard for {o.name}", pool, [h.name for h in pool], c.discard, c.discard, o)
            for h in await self.choose(p, ch):
                p.hand.remove(h)
                h.zone = "hand"
                self.say(f"{p.name} discards {h.name}.")
                self.move_from_hand_silent(h)

    def _mode_text(self, sp, m):
        return [e.op for e in m[0]]

    async def activate(self, p: Player, o: Obj, idx: int):
        ok, why = self.can_activate(p, o, idx)
        if not ok:
            raise IllegalAction(f"You can't activate {o.name}: {why}.", "602.5")
        ab = o.d.abilities[idx]
        c = ab.cost
        if ab.once_turn:
            if not hasattr(self, "act_used"):
                self.act_used = set()
            self.act_used.add((o.id, idx))
        x = 0
        if c.mana.x:
            mx = self.max_x(p, c.mana)
            ch = Choice("x", f"Choose X for {o.name}", list(range(0, mx + 1)), [str(i) for i in range(0, mx + 1)],
                        1, 1, o, [mx])
            x = (await self.choose(p, ch))[0]
        targets = []
        if ab.targets:
            targets = await self._pick_targets(ab.targets, p, o, ab.effects)
            if targets is None:
                raise IllegalAction("No legal targets.", "602.2b")
        sac_obj = None
        if c.sac_filter is not None:
            cands = [z for z in self.battlefield if z.controller is p and c.sac_filter.matches(self, z, p, o)]
            ch = Choice("sacrifice", f"Choose a permanent to sacrifice for {o.name}", cands,
                        [z.name for z in cands], 1, 1, o)
            sac_obj = (await self.choose(p, ch))[0]
        plan = self.affordable(p, c.mana, x)
        if plan is None:
            raise IllegalAction("You can't pay that cost.", "602.2b")
        discards = []
        if c.discard:
            pool = [h for h in p.hand if h is not o]
            ch = Choice("discard", f"Discard for {o.name}", pool, [h.name for h in pool], c.discard, c.discard, o)
            discards = await self.choose(p, ch)
        # pay
        if c.tap:
            o.tapped = True
        if c.life:
            p.life -= c.life
        if c.loyalty is not None:
            lx = 0
            if c.loyalty_x:
                mx = o.counters["loyalty"]
                ch = Choice("x", f"Choose X for {o.name}", list(range(0, mx + 1)), [str(i) for i in range(0, mx + 1)],
                            1, 1, o, [mx])
                lx = (await self.choose(p, ch))[0]
                x = lx
            o.counters["loyalty"] += c.loyalty - lx
            o.used_loyalty = True
        self._execute_payment(p, plan, c.mana, x)
        for dcard in discards:
            p.hand.remove(dcard)
            dcard.zone = "hand"
            self.move(dcard, "graveyard")
        if sac_obj is not None:
            self.say(f"{p.name} sacrifices {sac_obj.name}.")
            self.move(sac_obj, "graveyard")
        if c.sac_self:
            self.move(o, "graveyard")
        if c.exile_self:
            self.move(o, "exile")
        if any(e.op == "cycle" for e in ab.effects):
            self.say(f"{p.name} cycles {o.name}.")
            self.move(o, "graveyard")
        item = StackItem(self._new_stack_id(), "ability", o, p, ab, list(ab.effects), list(ab.targets),
                         targets, x=x, text=ab.text)
        self.stack.append(item)
        self.say(f"{p.name} activates {o.name}: {self._short(ab.text, 90)}", "activate")
        self.invalidate()
        await self._ward_triggers(item)
        self.emit("activated", obj=o, player=p)
