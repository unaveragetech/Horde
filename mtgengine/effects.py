"""Resolution of spells and abilities (CR 608) and the effect primitives."""
from __future__ import annotations

from typing import Optional

from .abilities import Effect, Filter
from .cards import ManaCost, plan_payment, token_def
from .state import Choice, Obj, Player, StackItem

TOKEN_TEXT = {
    "Treasure": "{T}, Sacrifice ~: Add one mana of any color.",
    "Food": "{2}, {T}, Sacrifice ~: You gain 3 life.",
    "Clue": "{2}, Sacrifice ~: Draw a card.",
}


class EffectsMixin:
    # ------------------------------------------------------------ resolution
    async def resolve_item(self, item: StackItem):
        if item.countered:
            if item.kind == "spell":
                self.move(item.src, "graveyard")
            return
        if item.kind == "spell":
            await self._resolve_spell(item)
        else:
            await self._resolve_ability(item)

    def _still_legal(self, t, spec, item) -> bool:
        if isinstance(t, Player):
            return not t.lost
        if isinstance(t, StackItem):
            return t in self.stack
        if spec is not None and spec.kind == "gycard":
            return t.zone == "graveyard"
        if t.zone != "battlefield":
            return False
        if spec is not None and spec.kind == "obj" and not spec.filt.matches(self, t, item.ctrl, item.src):
            return False
        return self.can_target(t, item.ctrl, item.src)

    def _all_targets_illegal(self, parts, item) -> bool:
        total = legal = 0
        for effs, specs, tg in parts:
            for spec, lst in zip(specs, tg):
                for t in lst:
                    total += 1
                    legal += self._still_legal(t, spec, item)
        return total > 0 and legal == 0

    async def _resolve_spell(self, item: StackItem):
        o, d, p = item.src, item.src.d, item.ctrl
        parts = item.parts
        if self._all_targets_illegal(parts, item):
            self.say(f"{o.name} fizzles (all targets illegal).")
            self.move(o, "graveyard")
            return
        if item.aura_target is not None and (item.aura_target.zone != "battlefield"):
            self.say(f"{o.name} fizzles (its target is gone).")
            self.move(o, "graveyard")
            return
        if not item.ab or item.ab.complete is False:
            if item.ab is not None or any(not a.complete for a in d.abilities if a.kind == "spell"):
                self.judge(f"The engine only partially implements {o.name}; resolving the parts it understands.")
        for effs, specs, tg in parts:
            await self.run_effects(item, effs, specs, tg)
            if self.over:
                return
        if d.is_permanent:
            self.say(f"{o.name} resolves.")
            o.x_value = item.x
            await self.enter(o, p, origin="stack")
            if item.aura_target is not None:
                o.attached_to = item.aura_target
                self.invalidate()
        else:
            self.move(o, "graveyard")

    async def _resolve_ability(self, item: StackItem):
        if getattr(item.ab, "icnd", None) is not None and not self.cond_ok(item.src, item.ab.icnd):
            self.say(f"{item.src.name}'s trigger does nothing (its \"if\" is no longer true).")
            return
        parts = [(item.effects, item.specs, item.targets)]
        if self._all_targets_illegal(parts, item):
            self.say(f"{item.src.name}'s ability fizzles.")
            return
        for ab_part in parts:
            await self.run_effects(item, *ab_part)

    # ------------------------------------------------------------ helpers
    def _count(self, f: Filter, ctrl: Player, src: Obj) -> int:
        return sum(1 for o in self.battlefield if f.matches(self, o, ctrl, src))

    def _amount(self, a: dict, item: StackItem, key="n") -> int:
        n = a.get(key, a.get("amount"))
        if n == "X":
            n = item.x
        elif n == "power":
            n = max(0, self.power(item.src) or 0)
        if n is None:
            n = 1
        if a.get("per") is not None:
            n *= self._count(a["per"], item.ctrl, item.src)
        return n

    def _players(self, a: dict, item: StackItem, targets) -> list:
        w = a.get("who")
        if w == "you":
            return [item.ctrl]
        if w == "each":
            return list(self.alive)
        if w == "each_opp":
            return self.opponents(item.ctrl)
        if "tgt" in a and w != "tgt_controller":
            return [t for t in targets[a["tgt"]] if isinstance(t, Player) and not t.lost]
        if w == "tgt_controller":
            return [t.controller for t in targets[a["tgt"]] if isinstance(t, Obj)]
        return [item.ctrl]

    def _subjects(self, a: dict, item: StackItem, targets) -> list:
        if a.get("self"):
            return [item.src]
        if "group" in a:
            return [o for o in list(self.battlefield) if a["group"].matches(self, o, item.ctrl, item.src)]
        if "tgt" in a:
            return list(targets[a["tgt"]])
        if "who" in a:
            return self._players(a, item, targets)
        return []

    async def run_effects(self, item: StackItem, effects: list, specs: list, targets: list):
        did = True
        snap = {"ctrl": {i: lst[0].controller for i, lst in enumerate(targets)
                         if lst and isinstance(lst[0], Obj)}}
        for lst in targets:
            for t in lst:
                if isinstance(t, Obj) and t.zone == "battlefield":
                    snap[t.id] = {"power": self.power(t)}
        for e in effects:
            if self.over:
                return
            if e.if_you_do and not did:
                continue
            if e.cond == "kicked" and not item.src.kicked:
                continue
            if e.cnd is not None and not self.cond_ok(item.src, e.cnd):
                continue
            if e.optional:
                did = await self.ask_yes(item.ctrl, f"{item.src.name}: you may — {self._short(item.text, 120)}. Do it?", item.src)
                if not did:
                    continue
            else:
                did = True
            fn = getattr(self, "fx_" + e.op, None)
            if fn is None:
                self.judge(f"Effect '{e.op}' isn't implemented.")
                continue
            # keep legal-target filtering per subject
            tg = [[t for t in lst if self._still_legal(t, specs[i] if i < len(specs) else None, item)]
                  for i, lst in enumerate(targets)]
            try:
                r = await fn(e.a, item, tg, snap)
                if r is False:
                    did = False
            except Exception as ex:           # a bug in one effect must never kill the whole game
                import traceback
                self.errors.append((item.src.name, e.op, traceback.format_exc()))
                self.judge(f"Engine error while resolving {item.src.name} ({e.op}): {ex!r}. Skipping that effect.")
            self.invalidate()

    # ------------------------------------------------------------ damage
    def deal_damage(self, src: Obj, tgt, n: int, combat: bool = False) -> int:
        if n <= 0:
            return 0
        if isinstance(tgt, Obj) and self.protected_from(tgt, src):
            self.say(f"Damage from {src.name} to {tgt.name} is prevented (protection).")
            return 0
        if isinstance(tgt, Player):
            tgt.life -= n
            if combat and src.is_commander:
                tgt.cmd_damage[src.id] += n
            self.say(f"{src.name} deals {n} damage to {tgt.name} (life {tgt.life}).", "damage")
            self.emit("damage_player", obj=src, player=tgt, amount=n, combat=combat)
            if combat:
                self.emit("combat_damage_player", obj=src, player=src.controller, victim=tgt, amount=n)
        else:
            if "creature" in self.types_of(tgt):
                tgt.damage += n
                if self.has_kw(src, "deathtouch"):
                    tgt.dt_damage = True
            if "planeswalker" in self.types_of(tgt):
                tgt.counters["loyalty"] -= n
            self.say(f"{src.name} deals {n} damage to {tgt.name}.", "damage")
            self.emit("damaged", obj=tgt, player=tgt.controller, source=src, amount=n)
        if self.has_kw(src, "lifelink"):
            self.gain_life(src.controller, n)
        self.invalidate()
        return n

    def gain_life(self, p: Player, n: int):
        if n <= 0 or p.lost:
            return
        p.life += n
        self.say(f"{p.name} gains {n} life (life {p.life}).")
        self.emit("lifegain", player=p, amount=n)

    def lose_life(self, p: Player, n: int):
        if n <= 0 or p.lost:
            return
        p.life -= n
        self.say(f"{p.name} loses {n} life (life {p.life}).")

    # ------------------------------------------------------------ effect primitives
    async def fx_damage(self, a, item, tg, snap):
        n = self._amount(a, item, "amount")
        for s in self._subjects(a, item, tg):
            if isinstance(s, (Player, Obj)):
                self.deal_damage(item.src, s, n)

    async def fx_fight(self, a, item, tg, snap):
        x, y = tg[a["a"]], tg[a["b"]]
        if x and y:
            self.deal_damage(x[0], y[0], max(0, self.power(x[0]) or 0))
            self.deal_damage(y[0], x[0], max(0, self.power(y[0]) or 0))

    async def fx_bite(self, a, item, tg, snap):
        x, y = tg[a["a"]], tg[a["b"]]
        if x and y:
            self.deal_damage(x[0], y[0], max(0, self.power(x[0]) or 0))

    async def fx_draw(self, a, item, tg, snap):
        n = self._amount(a, item)
        for p in self._players(a, item, tg):
            got = self.draw(p, n)
            self.say(f"{p.name} draws {len(got)} card(s).")

    async def fx_gain_life(self, a, item, tg, snap):
        n = self._amount(a, item)
        for p in self._players(a, item, tg):
            self.gain_life(p, n)

    async def fx_gain_life_power(self, a, item, tg, snap):
        for t in tg[a["tgt"]] if a["tgt"] < len(tg) else []:
            pass
        for lst in tg:
            for t in lst:
                pw = snap.get(t.id, {}).get("power") if isinstance(t, Obj) else None
                if pw:
                    self.gain_life(t.controller if t.zone == "battlefield" else t.owner, pw)

    async def fx_lose_life(self, a, item, tg, snap):
        n = self._amount(a, item)
        players = self._players(a, item, tg)
        if a.get("who") == "tgt_controller":
            c = snap.get("ctrl", {}).get(a["tgt"])
            players = [c] if c else []
        for p in players:
            self.lose_life(p, n)

    async def fx_discard(self, a, item, tg, snap):
        for p in self._players(a, item, tg):
            n = len(p.hand) if a["n"] == "all" else min(self._amount(a, item), len(p.hand))
            if n <= 0:
                continue
            if a.get("random"):
                picks = self.rng.sample(p.hand, n)
            else:
                ch = Choice("discard", f"Discard {n} card(s)", list(p.hand), [o.name for o in p.hand], n, n,
                            item.src, list(p.hand[-n:]))
                picks = await self.choose(p, ch)
            for o in picks:
                self.say(f"{p.name} discards {o.name}.")
                p.hand.remove(o)
                o.zone = "hand"
                self.move_from_hand_silent(o)

    async def fx_mill(self, a, item, tg, snap):
        n = self._amount(a, item)
        for p in self._players(a, item, tg):
            for _ in range(n):
                if p.library:
                    self.move(p.library[0], "graveyard")

    async def fx_scry(self, a, item, tg, snap):
        p = item.ctrl
        top = p.library[:a["n"]]
        if not top:
            return
        ch = Choice("scry", f"Scry {len(top)}: choose cards to put on the BOTTOM (the rest stay on top)",
                    list(top), [o.name for o in top], 0, len(top), item.src, [])
        bot = await self.choose(p, ch)
        for o in bot:
            p.library.remove(o)
            p.library.append(o)
        self.say(f"{p.name} scries {len(top)} ({len(bot)} to the bottom).")

    async def fx_surveil(self, a, item, tg, snap):
        p = item.ctrl
        top = p.library[:a["n"]]
        if not top:
            return
        ch = Choice("scry", f"Surveil {len(top)}: choose cards to put into your graveyard", list(top),
                    [o.name for o in top], 0, len(top), item.src, [])
        for o in await self.choose(p, ch):
            self.move(o, "graveyard")

    async def fx_destroy(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj) and o.zone == "battlefield":
                if self.has_kw(o, "indestructible"):
                    self.say(f"{o.name} is indestructible and survives.")
                    continue
                if self.try_regenerate(o):
                    continue
                self.say(f"{o.name} is destroyed.")
                self.move(o, "graveyard")

    async def fx_exile(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj) and o.zone == "battlefield":
                self.say(f"{o.name} is exiled.")
                self.move(o, "exile")
                if a.get("until_leaves"):
                    if item.src.zone == "battlefield":
                        item.src.held.append(o)
                    else:           # the holder already left: the card comes right back (CR 610.3c)
                        self.move(o, "battlefield", controller=o.owner)

    async def fx_pay(self, a, item, tg, snap):
        cost = a["cost"]
        plan = self.affordable(item.ctrl, cost)
        if not plan:
            return False
        self._execute_payment(item.ctrl, plan, cost, 0)
        self.say(f"{item.ctrl.name} pays {cost}.")

    async def fx_paycost(self, a, item, tg, snap):
        p = item.ctrl
        k = a["kind"]
        if k == "life":
            if p.life <= a["n"]:
                return False
            p.life -= a["n"]
            self.say(f"{p.name} pays {a['n']} life.")
            return True
        if k == "discard":
            if not p.hand:
                return False
            ch = Choice("discard", f"{item.src.name}: discard a card", list(p.hand), [o.name for o in p.hand], 1, 1,
                        item.src, [p.hand[-1]])
            c = (await self.choose(p, ch))[0]
            p.hand.remove(c)
            c.zone = "hand"
            self.say(f"{p.name} discards {c.name}.")
            self.move_from_hand_silent(c)
            return True
        cands = [x for x in self.battlefield if x.controller is p and a["filt"].matches(self, x, p, item.src)
                 and not (a["filt"].other and x is item.src)]
        if not cands:
            return False
        ch = Choice("sacrifice", f"{item.src.name}: sacrifice a permanent", cands, [x.name for x in cands], 1, 1,
                    item.src)
        c = (await self.choose(p, ch))[0]
        self.say(f"{p.name} sacrifices {c.name}.")
        self.move(c, "graveyard")
        return True

    async def fx_proliferate(self, a, item, tg, snap):
        n = 0
        for o in list(self.battlefield):
            if o.controller is item.ctrl or o.controller is not item.ctrl and (o.counters.get("-1/-1") or o.counters.get("poison")):
                for k in list(o.counters):
                    if o.counters[k] > 0 and (o.controller is item.ctrl) == (k not in ("-1/-1",)):
                        o.counters[k] += 1
                        n += 1
        for p in self.opponents(item.ctrl):
            if getattr(p, "poison", 0):
                p.poison += 1
        self.say(f"{item.ctrl.name} proliferates ({n} counters added).")
        self.invalidate()

    async def fx_regenerate(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj) and o.zone == "battlefield":
                o.counters["regen"] += 1
                self.say(f"{o.name} gets a regeneration shield until end of turn.")

    async def fx_monarch(self, a, item, tg, snap):
        self.monarch = item.ctrl
        self.say(f"{item.ctrl.name} becomes the monarch.")

    async def fx_gaincontrol(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj) and o.zone == "battlefield":
                o.controller = item.ctrl
                o.entered_turn = self.turn
                self.say(f"{item.ctrl.name} gains control of {o.name}.")
        self.invalidate()

    async def fx_look(self, a, item, tg, snap):
        p = item.ctrl
        top = [p.library.pop(0) for _ in range(min(a["n"], len(p.library)))] if p.library else []
        for o in top:
            o.zone = "limbo"
        f = a.get("filt")
        picks = [o for o in top if f is None or self._search_match(f, o)]
        chosen = None
        if picks:
            take = min(a.get("take", 1), len(picks))
            ch = Choice("search", f"{item.src.name}: choose {take} card(s) from the top {len(top)}", picks,
                        [o.name for o in picks], take if a.get("filt") is None else 0, take, item.src)
            r = await self.choose(p, ch)
            chosen = list(r or [])
        else:
            chosen = []
        for o in top:
            if o in chosen:
                continue
            if a.get("rest") == "graveyard":
                o.zone = "library"
                self.move(o, "graveyard")
            else:
                o.zone = "library"
                p.library.append(o)
        for c in chosen:
            c.zone = "library"
            self.say(f"{p.name} takes {c.name} from the top of their library.")
            self.move(c, a.get("dest", "hand"), tapped=bool(a.get("tapped")))

    async def fx_bounce(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj) and o.zone == "battlefield":
                self.say(f"{o.name} returns to its owner's hand.")
                self.move(o, "hand")

    async def fx_tap(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj):
                o.tapped = True

    async def fx_untap(self, a, item, tg, snap):
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj):
                o.tapped = False

    async def fx_sacrifice_self(self, a, item, tg, snap):
        if item.src.zone == "battlefield":
            self.move(item.src, "graveyard")

    async def fx_counter(self, a, item, tg, snap):
        for t in tg[a["tgt"]]:
            if not isinstance(t, StackItem) or t not in self.stack:
                continue
            if a.get("unless_pay"):
                cost = ManaCost(generic=a["unless_pay"])
                plan = self.affordable(t.ctrl, cost)
                if plan and await self.ask_yes(t.ctrl, f"Pay {{{a['unless_pay']}}} so {t.src.name} isn't countered?", item.src):
                    self._execute_payment(t.ctrl, plan, cost, 0)
                    self.say(f"{t.ctrl.name} pays {a['unless_pay']} and {t.src.name} is not countered.")
                    continue
            if self.has_kw(t.src, "uncounterable") or "can't be countered" in t.src.d.text.lower():
                self.say(f"{t.src.name} can't be countered.")
                continue
            self.stack.remove(t)
            t.countered = True
            self.say(f"{t.src.name} is countered.", "counter")
            self.move(t.src, "graveyard")

    async def fx_ward(self, a, item, tg, snap):
        target = a["target_item"]
        if target not in self.stack:
            return
        cost = ManaCost(generic=a["n"])
        plan = self.affordable(target.ctrl, cost)
        if plan and await self.ask_yes(target.ctrl, f"Pay ward {{{a['n']}}} or {target.src.name} is countered?", item.src):
            self._execute_payment(target.ctrl, plan, cost, 0)
            self.say(f"{target.ctrl.name} pays the ward cost.")
            return
        self.stack.remove(target)
        target.countered = True
        self.say(f"Ward counters {target.src.name}.", "counter")
        if target.kind == "spell":
            self.move(target.src, "graveyard")

    def create_token(self, ctrl: Player, e_a: dict, n: int):
        made = []
        for _ in range(n):
            nm = e_a["name"]
            d = token_def(nm, e_a["p"], e_a["t"], e_a["colors"], e_a["types"], e_a["subtypes"], e_a["kws"],
                          TOKEN_TEXT.get(nm, ""))
            o = self.new_obj(d, ctrl, True)
            o.zone = "stack"
            self.move(o, "battlefield", controller=ctrl)
            made.append(o)
        if made:
            desc = f"{made[0].name} ({made[0].d.power}/{made[0].d.toughness})" if made[0].d.power is not None else made[0].name
            self.say(f"{ctrl.name} creates {n} × {desc} token(s).")
        return made

    async def fx_token(self, a, item, tg, snap):
        n = self._amount(a, item)
        owner = item.ctrl
        if a.get("ctrl_tgt") is not None:
            owner = snap.get("ctrl", {}).get(a["ctrl_tgt"], item.ctrl)
        made = self.create_token(owner, a, n)
        enters = a.get("enters")
        if enters and made:
            src = item.src
            if enters == "attacking" and src.id in self.attackers:
                for o in made:
                    self.attackers[o.id] = self.attackers[src.id]
            elif enters == "blocking" and item.evt and item.evt.get("attacker") is not None:
                att = item.evt["attacker"]
                for o in made:
                    self.blockers.setdefault(att.id, []).append(o)

    def add_temp(self, objs, dp=0, dt=0, kws=(), until="eot"):
        ids = {o.id for o in objs}
        if ids:
            self.temps.append({"ids": ids, "dp": dp, "dt": dt, "kws": set(kws), "until": until})
            self.invalidate()

    async def fx_pump(self, a, item, tg, snap):
        subs = [o for o in self._subjects(a, item, tg) if isinstance(o, Obj) and o.zone == "battlefield"]

        def val(v):
            if v == "+x":
                return item.x
            if v == "-x":
                return -item.x
            return v
        self.add_temp(subs, val(a.get("dp", 0)), val(a.get("dt", 0)), a.get("kws", ()))
        if subs:
            self.say(f"{', '.join(o.name for o in subs[:4])} get(s) {a.get('dp', 0):+}/{a.get('dt', 0):+}"
                     f"{' and ' + ', '.join(a['kws']) if a.get('kws') else ''} until end of turn."
                     if isinstance(a.get("dp", 0), int) and isinstance(a.get("dt", 0), int) else "A creature is pumped.")

    async def fx_addcounter(self, a, item, tg, snap):
        n = self._amount(a, item)
        for o in self._subjects(a, item, tg):
            if isinstance(o, Obj) and o.zone == "battlefield":
                kind = a.get("kind", "+1/+1")
                o.counters[kind] += n
                self.say(f"{o.name} gets {n} {kind} counter(s).")

    async def fx_search(self, a, item, tg, snap):
        if a.get("who") == "tgt_controller":
            p = snap.get("ctrl", {}).get(a["tgt"])
            if p is None or p.lost:
                return
        else:
            ps = self._players(a, item, tg)
            if not ps:
                return
            p = ps[0]
        f: Filter = a["filt"]
        cands = [o for o in p.library if self._search_match(f, o)]
        n = min(a["n"], len(cands))
        if n == 0:
            self.say(f"{p.name} searches their library but finds nothing.")
            self.rng.shuffle(p.library)
            return
        lo = 0 if a.get("upto") else n
        ch = Choice("search", f"Search your library: choose {'up to ' if lo == 0 else ''}{n} card(s)", cands,
                    [o.name for o in cands], lo, n, item.src, cands[:n])
        picks = await self.choose(p, ch)
        for o in picks:
            if a["dest"] == "battlefield":
                self.say(f"{p.name} puts {o.name} onto the battlefield{' tapped' if a['tapped'] else ''}.")
                await self.enter(o, p, tapped=a["tapped"])
            elif a["dest"] == "hand":
                self.say(f"{p.name} puts {o.name} into their hand.")
                self._remove_from_zone_safe(o, "library")
                o.zone = "hand"
                p.hand.append(o)
            else:
                self._remove_from_zone_safe(o, "library")
                o.zone = "library"
                p.library.insert(0, o)
        self.rng.shuffle(p.library)

    @staticmethod
    def _search_match(f: Filter, o: Obj) -> bool:
        d = o.d
        if f.types and "permanent" not in f.types and not (d.types & f.types):
            return False
        if f.subtypes and not (d.subtypes & f.subtypes):
            return False
        if f.basic and "basic" not in d.supertypes:
            return False
        if f.cmc_min is not None and d.cmc < f.cmc_min:
            return False
        if f.cmc_max is not None and d.cmc > f.cmc_max:
            return False
        return True

    async def fx_return_gy(self, a, item, tg, snap):
        for o in tg[a["tgt"]]:
            if o.zone != "graveyard":
                continue
            if a["dest"] == "hand":
                self.say(f"{o.name} returns to {o.owner.name}'s hand.")
                self.move(o, "hand")
            else:
                self.say(f"{o.name} returns to the battlefield.")
                await self.enter(o, item.ctrl)

    async def fx_edict(self, a, item, tg, snap):
        for p in self._players(a, item, tg):
            n = a["n"] or 1
            for _ in range(n):
                cands = [o for o in self.battlefield if o.controller is p and a["filt"].matches(self, o, p, item.src)]
                if not cands:
                    break
                ch = Choice("sacrifice", f"Sacrifice a permanent ({a['filt'].types})", cands,
                            [o.name for o in cands], 1, 1, item.src, [min(cands, key=lambda o: o.d.cmc)])
                o = (await self.choose(p, ch))[0]
                self.say(f"{p.name} sacrifices {o.name}.")
                self.move(o, "graveyard")

    async def fx_mana(self, a, item, tg, snap):
        opts = a["options"]
        pick = opts[0]
        if len(opts) > 1:
            ch = Choice("other", "Choose a color of mana", opts, opts, 1, 1, item.src, [opts[0]])
            pick = (await self.choose(item.ctrl, ch))[0]
        if pick == "CMD":
            pick = sorted(item.ctrl.identity)[0] if item.ctrl.identity else "C"
        for c in pick:
            item.ctrl.pool[c] += 1

    async def fx_cycle(self, a, item, tg, snap):
        self.draw(item.ctrl, 1)

    async def fx_attach(self, a, item, tg, snap):
        for t in tg[a["tgt"]]:
            if t.zone == "battlefield" and item.src.zone == "battlefield":
                item.src.attached_to = t
                self.say(f"{item.src.name} is attached to {t.name}.")
