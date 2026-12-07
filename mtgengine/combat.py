"""Combat phase (CR 506-511)."""
from __future__ import annotations

from .abilities import LANDWALKS
from .state import IllegalAction, Obj, Player


class CombatMixin:
    # ------------------------------------------------------------ legality
    def can_attack_with(self, o: Obj) -> bool:
        return (o.zone == "battlefield" and o.controller is self.active and self.is_creature(o) and not o.tapped
                and not self.summoning_sick(o) and not self.has_kw(o, "defender")
                and not self.has_kw(o, "cant_attack"))

    def attack_candidates(self, p: Player) -> list:
        return [o for o in self.battlefield if o.controller is p and self.can_attack_with(o)]

    def can_block(self, blocker: Obj, attacker: Obj) -> bool:
        if blocker.zone != "battlefield" or attacker.zone != "battlefield":
            return False
        if not self.is_creature(blocker) or blocker.tapped or self.has_kw(blocker, "cant_block"):
            return False
        for lw, sub in LANDWALKS.items():
            if self.has_kw(attacker, lw) and any(sub in self.subtypes_of(l) for l in self.battlefield
                                                 if l.controller is blocker.controller and "land" in l.d.types):
                return False
        if blocker.controller is not self.attackers.get(attacker.id):
            return False
        if self.has_kw(attacker, "unblockable") or "can't be blocked" in attacker.d.text.lower().split("\n")[0][:40]:
            return False
        if self.has_kw(attacker, "flying") and not (self.has_kw(blocker, "flying") or self.has_kw(blocker, "reach")):
            return False
        if self.has_kw(attacker, "shadow") and not self.has_kw(blocker, "shadow"):
            return False
        if self.protected_from(attacker, blocker):
            return False
        return True

    def validate_attack(self, p: Player, decl: dict) -> None:
        cands = {o.id for o in self.attack_candidates(p)}
        opps = set(q.idx for q in self.opponents(p))
        for o, defender in decl.items():
            if o.id not in cands:
                reason = ("is tapped" if o.tapped else "has summoning sickness" if self.summoning_sick(o)
                          else "has defender" if self.has_kw(o, "defender") else "can't attack")
                raise IllegalAction(f"{o.name} {reason} and can't be declared as an attacker.", "508.1")
            if defender.idx not in opps:
                raise IllegalAction(f"{o.name} must attack an opponent still in the game.", "508.1b")

    def validate_blocks(self, p: Player, decl: dict) -> None:
        """decl: blocker Obj -> attacker Obj"""
        per_attacker: dict = {}
        for b, a in decl.items():
            if b.controller is not p:
                raise IllegalAction(f"{b.name} isn't yours to block with.", "509.1")
            if not self.can_block(b, a):
                raise IllegalAction(f"{b.name} can't legally block {a.name}.", "509.1b")
            per_attacker.setdefault(a.id, []).append(b)
        for aid, lst in per_attacker.items():
            a = next(o for o in self.battlefield if o.id == aid)
            if self.has_kw(a, "menace") and len(lst) < 2:
                raise IllegalAction(f"{a.name} has menace and can't be blocked except by two or more creatures.", "702.111b")

    # ------------------------------------------------------------ the phase
    async def combat_phase(self):
        ap = self.active
        await self.run_step("begin_combat")
        if self.over:
            return
        # declare attackers
        self.step = "declare_attackers"
        self.attackers.clear()
        self.blockers.clear()
        cands = self.attack_candidates(ap)
        decl: dict = {}
        if cands and self.opponents(ap):
            for _ in range(3):
                try:
                    decl = await ap.agent.declare_attackers(self, ap, cands, self.opponents(ap)) or {}
                    self.validate_attack(ap, decl)
                    break
                except IllegalAction as e:
                    self.judge(str(e))
                    if ap.agent:
                        ap.agent.notify(self, f"Illegal attack: {e}")
                    decl = {}
        forced = [o for o in cands if self.has_kw(o, "must_attack") and o not in decl]
        if forced and self.opponents(ap):
            tgt = self.opponents(ap)[0]
            for o in forced:
                decl[o] = tgt
                self.judge(f"{o.name} attacks each combat if able.")
        if not decl:
            if cands:
                self.say(f"{ap.name} doesn't attack.")
            return
        for o, dfn in decl.items():
            self.attackers[o.id] = dfn
            if not self.has_kw(o, "vigilance"):
                o.tapped = True
        if len(decl) == 1:
            (lone,) = decl
            ex = sum(1 for x in self.battlefield if x.controller is ap and self.has_kw(x, "exalted"))
            if ex:
                self.add_temp([lone], ex, ex)
                self.say(f"Exalted: {lone.name} gets +{ex}/+{ex} for attacking alone.", "trigger")
        self.invalidate()
        by_def: dict = {}
        for o, dfn in decl.items():
            by_def.setdefault(dfn.name, []).append(o.name)
        for dn, names in by_def.items():
            self.say(f"{ap.name} attacks {dn} with {', '.join(names)}.", "attack")
        self.emit("attack_declared", player=ap, attackers=list(decl))
        for o in list(decl):
            self.emit("attacks", obj=o, player=ap, defender=decl[o])
        self.step = "declare_attackers"
        await self.check_state()
        if self.over:
            return
        await self.priority_round()
        if self.over:
            return
        live = [o for o in self.battlefield if o.id in self.attackers]
        if not live:
            return
        # declare blockers
        self.step = "declare_blockers"
        for p in self.players:
            p.pool.clear()
        defenders = []
        for o in live:
            d = self.attackers[o.id]
            if d not in defenders and not d.lost:
                defenders.append(d)
        defenders.sort(key=lambda q: (q.idx - ap.idx) % len(self.players))
        for dp in defenders:
            mine = [o for o in live if self.attackers.get(o.id) is dp]
            blockers_avail = [b for b in self.battlefield if b.controller is dp and self.is_creature(b) and not b.tapped]
            if not mine or not blockers_avail:
                continue
            bl: dict = {}
            for _ in range(3):
                try:
                    bl = await dp.agent.declare_blockers(self, dp, mine, blockers_avail) or {}
                    self.validate_blocks(dp, bl)
                    break
                except IllegalAction as e:
                    self.judge(str(e))
                    if dp.agent:
                        dp.agent.notify(self, f"Illegal block: {e}")
                    bl = {}
            for b, a in bl.items():
                self.blockers.setdefault(a.id, []).append(b)
                self.say(f"{dp.name} blocks {a.name} with {b.name}.", "block")
        for aid, lst in self.blockers.items():
            a = next((o for o in self.battlefield if o.id == aid), None)
            if a:
                for b in lst:
                    self.emit("blocks", obj=b, player=b.controller, attacker=a)
                self.emit("blocked", obj=a, player=a.controller)
        for aid in list(self.attackers):
            if aid not in self.blockers:
                a = next((o for o in self.battlefield if o.id == aid), None)
                if a:
                    self.emit("unblocked", obj=a, player=a.controller)
        await self.run_step("declare_blockers", priority=True)
        if self.over:
            return
        live = [o for o in self.battlefield if o.id in self.attackers]
        blockers_all = [b for lst in self.blockers.values() for b in lst if b.zone == "battlefield"]
        fs = any(self.has_kw(o, "first strike") or self.has_kw(o, "double strike") for o in live + blockers_all)
        if fs:
            await self.run_step("first_strike_damage", before=lambda: self._combat_damage(True))
            if self.over:
                return
        await self.run_step("combat_damage", before=lambda: self._combat_damage(False))
        if self.over:
            return
        await self.run_step("end_combat")
        self.attackers.clear()
        self.blockers.clear()

    def _deals_this_step(self, o: Obj, first: bool) -> bool:
        fs = self.has_kw(o, "first strike")
        ds = self.has_kw(o, "double strike")
        return (fs or ds) if first else (not fs or ds)

    def _lethal(self, attacker: Obj, victim: Obj) -> int:
        t = self.toughness(victim) or 0
        need = max(0, t - victim.damage)
        if self.has_kw(attacker, "deathtouch"):
            return 1 if need > 0 else 0
        return need

    def _combat_damage(self, first: bool):
        plan = []   # (src, target, amount)
        for aid, defender in list(self.attackers.items()):
            a = next((o for o in self.battlefield if o.id == aid), None)
            if a is None or not self._deals_this_step(a, first):
                continue
            power = max(0, self.power(a) or 0)
            if power == 0:
                continue
            blocked = aid in self.blockers
            blks = [b for b in self.blockers.get(aid, []) if b.zone == "battlefield"]
            if not blocked:
                if not defender.lost:
                    plan.append((a, defender, power))
            elif blks:
                left = power
                order = sorted(blks, key=lambda b: -(self.power(b) or 0))
                for b in order:
                    need = self._lethal(a, b)
                    give = min(left, need) if need > 0 else 0
                    if give:
                        plan.append((a, b, give))
                        left -= give
                if left > 0:
                    if self.has_kw(a, "trample") and not defender.lost:
                        plan.append((a, defender, left))
                    else:
                        plan.append((a, order[-1] if order else blks[0], left))
            elif self.has_kw(a, "trample") and not defender.lost:
                plan.append((a, defender, power))
            # blockers hit back
            for b in blks:
                if self._deals_this_step(b, first):
                    bp = max(0, self.power(b) or 0)
                    if bp:
                        plan.append((b, a, bp))
        for src, tgt, n in plan:
            if isinstance(tgt, Obj) and tgt.zone != "battlefield":
                continue
            if self.deal_damage(src, tgt, n, combat=True) and isinstance(tgt, Obj) and self.is_creature(tgt):
                self.emit("combat_damage_creature", obj=src, player=src.controller, victim=tgt)
        self.invalidate()
