"""The story of one game: every visible interaction in order, and where each deck prevailed or failed.

It is worked out from the same table snapshots the screen draws, so it only ever knows what was public
(plus your own decisions). The verdicts are observations from counting, not a judgement of the rules engine.
"""
from __future__ import annotations

import threading

STEP = {"UNTAP": "Untap", "UPKEEP": "Upkeep", "DRAW": "Draw", "PRECOMBAT_MAIN": "Main 1", "BEGIN_COMBAT": "Combat",
        "DECLARE_ATTACKERS": "Attack", "DECLARE_BLOCKERS": "Block", "FIRST_COMBAT_DAMAGE": "First-strike damage",
        "COMBAT_DAMAGE": "Damage", "END_COMBAT": "End of combat", "POSTCOMBAT_MAIN": "Main 2", "END_TURN": "End", "CLEANUP": "Cleanup"}


def _stat():
    return {"turns": 0, "lands": 0, "missed": [], "spells": 0, "abilities": 0, "draws": 0, "countered": 0, "removed": 0,
            "dealt": 0, "taken": 0, "gained": 0, "attacks": 0, "life": [], "out": None, "killedBy": "", "best": None, "worst": None,
            "commander": "", "cast": {}}


class Chronicle:
    def __init__(self, decks: dict | None = None):
        self.decks = decks or {}           # player name -> deck id
        self.entries: list[dict] = []
        self.stats: dict[str, dict] = {}
        self.names: dict[str, str] = {}
        self.prev: dict | None = None
        self.turn, self.active, self.landed = 0, "", False
        self.pending: dict[str, int] = {}  # stack id -> entry number of the cast
        self.last_source: tuple = ("", "")  # who and what most recently acted
        self.swings: list[dict] = []
        self.declared: set = set()
        self.winner = None
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ recording
    def _add(self, kind: str, who: str, text: str, state: dict | None = None, **more) -> int:
        st = state or self.prev or {}
        n = len(self.entries)
        self.entries.append({"n": n, "turn": self.turn, "active": self.active, "step": STEP.get(st.get("step", ""), ""),
                             "kind": kind, "who": who, "text": text, **more})
        return n

    def _who(self, pid: str) -> str:
        return self.names.get(pid, "?")

    def _s(self, name: str) -> dict:
        return self.stats.setdefault(name, _stat())

    def decision(self, prompt: str, chosen: list[str]) -> None:
        with self.lock:
            self._add("decision", "You", f"{prompt} → {', '.join(chosen) if chosen else 'passed / none'}")

    def end(self, winner: str) -> None:
        with self.lock:
            if self.winner is None:
                self._close_turn()
                self.winner = winner or ""
                self._add("end", "", "Game over — " + (self.winner or "no winner"))

    def _close_turn(self) -> None:
        if self.turn and self.active and not self.landed:
            s = self._s(self.active)
            if s["out"] is None:
                s["missed"].append(self.turn)
                self._add("miss", self.active, "ended the turn without playing a land")

    def state(self, cur: dict) -> None:
        with self.lock:
            self._state(cur)

    def _state(self, cur: dict) -> None:
        prev = self.prev
        players = {p["id"]: p for p in cur.get("players", [])}
        for pid, p in players.items():
            self.names[pid] = p["name"]
            s = self._s(p["name"])
            cmd = (p.get("extra") or {}).get("cmdrs") or []
            if cmd:
                s["commander"] = " + ".join(cmd)
        started = any(p.get("life", 0) > 0 for p in players.values())
        if cur.get("turn", 0) and cur["turn"] != self.turn and started and cur.get("active") in self.names:
            self._close_turn()
            self.turn, self.active, self.landed = cur["turn"], self._who(cur.get("active", "")), False
            self.declared = set()
            self._s(self.active)["turns"] += 1
            for p in players.values():
                self._s(p["name"])["life"].append([self.turn, p.get("life", 0)])
            self._add("turn", self.active, f"Turn {self.turn}: {self.active}", cur,
                      life={p["name"]: p.get("life", 0) for p in players.values()})
        self.prev = cur
        if prev is None or not started:
            return
        old_stack = {o["id"]: o for o in prev.get("stack", [])}
        new_stack = {o["id"]: o for o in cur.get("stack", [])}
        log = " ".join(cur.get("log", []))
        cause = None
        # things that left the stack resolved (or were countered); what changed with them is their effect
        for sid, o in old_stack.items():
            if sid in new_stack:
                continue
            who = self._who(o.get("ctrl", ""))
            countered = "counter" in log.lower() and o["name"] in log and "+1/+1 counter" not in log
            cause = self._add("countered" if countered else "resolve", who,
                              f"{o['name']} {'is countered' if countered else 'resolves'}", cur, of=self.pending.pop(sid, None), card=o["name"])
            if countered:
                self._s(who)["countered"] += 1
            self.last_source = (who, o["name"])
        for sid, o in reversed(list(new_stack.items())):
            if sid in old_stack:
                continue
            who = self._who(o.get("ctrl", ""))
            s = self._s(who)
            spell = o.get("kind") == "spell"
            targets = ", ".join(o.get("targets") or [])
            self.pending[sid] = self._add("cast" if spell else "ability", who,
                                          f"{'casts' if spell else 'uses'} {o['name']}" + (f" → {targets}" if targets else ""),
                                          cur, card=o["name"], detail=o.get("text", ""), onto=o.get("targets") or [])
            s["spells" if spell else "abilities"] += 1
            if spell:
                s["cast"][o["name"]] = s["cast"].get(o["name"], 0) + 1
            self.last_source = (who, o["name"])
        self._board(prev, cur, cause)
        self._players(prev, cur, players, cause)
        self._combat(cur)

    def _board(self, prev: dict, cur: dict, cause) -> None:
        old = {p["id"]: p for p in prev.get("battlefield", [])}
        new = {p["id"]: p for p in cur.get("battlefield", [])}
        for pid, p in new.items():
            if pid in old:
                continue
            who = self._who(p.get("ctrl", ""))
            if "Land" in p.get("types", ""):
                self._add("land", who, f"puts {p['name']} onto the battlefield", cur, card=p["name"], of=cause)
                if who == self.active and not self.landed:
                    self.landed = True
                    self._s(who)["lands"] += 1
            else:
                self._add("enter", who, f"{'creates' if p.get('token') else 'gets'} {p['name']}" + (f" {p['pt']}" if p.get("pt") else ""),
                          cur, card=p["name"], of=cause)
        gone = [p for pid, p in old.items() if pid not in new]
        if not gone:
            return
        zone = {}
        for q in cur.get("players", []):
            for c in q.get("graveyard", []):
                zone[c["id"]] = "dies" if q else ""
        exiled = {c["id"] for c in cur.get("exile", [])}
        for p in gone:
            who = self._who(p.get("ctrl", ""))
            if self._s(who)["out"] is not None:
                continue
            how = "goes to the graveyard" if p["id"] in zone else "is exiled" if p["id"] in exiled else "leaves the battlefield"
            self._add("leave", who, f"loses {p['name']}: it {how}", cur, card=p["name"], of=cause, by=self.last_source[0])
            if "Land" not in p.get("types", ""):
                self._s(who)["removed"] += 1

    def _players(self, prev: dict, cur: dict, players: dict, cause) -> None:
        was = {p["id"]: p for p in prev.get("players", [])}
        fighting = "DAMAGE" in cur.get("step", "") or "DAMAGE" in prev.get("step", "")
        for pid, p in players.items():
            o = was.get(pid)
            if not o:
                continue
            name, s = p["name"], self._s(p["name"])
            drawn = o.get("library", 0) - p.get("library", 0)
            if self.turn and 0 < drawn <= 10 and p.get("handN", 0) > o.get("handN", 0):
                s["draws"] += drawn
                self._add("draw", name, f"draws {drawn} card{'s' if drawn > 1 else ''}", cur, of=cause)
            d = p.get("life", 0) - o.get("life", 0)
            if d and o.get("life", 0) > 0:
                source = (self.active, "combat") if fighting and d < 0 else self.last_source
                self._add("life", name, f"{'gains' if d > 0 else 'loses'} {abs(d)} life ({o['life']} → {p['life']})"
                          + (f" from {source[0]}'s {source[1]}" if d < 0 and source[0] else ""), cur, of=cause, amount=d)
                if d < 0:
                    s["taken"] -= d
                    if source[0] and source[0] != name:
                        self._s(source[0])["dealt"] -= d
                    s["killedBy"] = f"{source[0]}'s {source[1]}" if source[0] else ""
                else:
                    s["gained"] += d
                if abs(d) >= 5:
                    self.swings.append({"turn": self.turn, "who": name, "amount": d, "source": f"{source[0]}'s {source[1]}" if source[0] else ""})
            if p.get("lost") and not o.get("lost") and s["out"] is None:
                s["out"] = self.turn
                self._add("out", name, "is out of the game" + (f" (last hit: {s['killedBy']})" if s["killedBy"] else ""), cur)

    def _combat(self, cur: dict) -> None:
        board = {p["id"]: p for p in cur.get("battlefield", [])}
        for g in cur.get("combat", []):
            attackers = [board[a] for a in g.get("attackers", []) if a in board]
            if not attackers:
                continue
            key = ("a",) + tuple(sorted(a["id"] for a in attackers))
            who = self._who(attackers[0].get("ctrl", ""))
            if key not in self.declared:
                self.declared.add(key)
                target = self.names.get(g.get("defender", "")) or (board.get(g.get("defender", "")) or {}).get("name", "?")
                self._add("attack", who, f"attacks {target} with {', '.join(a['name'] + ' ' + a.get('pt', '') for a in attackers)}", cur)
                self._s(who)["attacks"] += 1
            blockers = [board[b] for b in g.get("blockers", []) if b in board]
            bkey = ("b",) + tuple(sorted(b["id"] for b in blockers))
            if blockers and bkey not in self.declared:
                self.declared.add(bkey)
                self._add("block", self._who(blockers[0].get("ctrl", "")),
                          f"blocks {', '.join(a['name'] for a in attackers)} with {', '.join(b['name'] for b in blockers)}", cur)

    # ------------------------------------------------------------------ verdicts
    def report(self) -> list[dict]:
        names = [n for n in self.stats if self.stats[n]["turns"] or self.stats[n]["commander"]]
        if not names:
            return []
        won = [n for n in names if self.winner and n in self.winner]
        top = {k: max(self.stats[n][k] for n in names) for k in ("dealt", "spells", "draws", "lands", "gained")}
        out = []
        for n in names:
            s = self.stats[n]
            good, bad = [], []
            early = [t for t in s["missed"] if s["turns"] and t <= 24]
            if s["turns"] >= 3 and len(early) >= 2:
                bad.append(f"Missed a land drop on {len(early)} turns (turn {', '.join(map(str, early[:5]))}): the mana fell behind.")
            elif s["turns"] >= 4 and not early:
                good.append("Never missed a land drop: the mana base delivered.")
            if s["turns"] >= 4 and s["spells"] / s["turns"] < 0.8:
                bad.append(f"Only {s['spells']} spells in {s['turns']} turns: cards sat in hand or were too expensive.")
            for key, text in (("dealt", "Dealt the most damage ({})."), ("spells", "Cast the most spells ({})."),
                              ("draws", "Drew the most cards ({})."), ("gained", "Gained the most life ({}).")):
                if s[key] >= 5 and s[key] == top[key]:
                    good.append(text.format(s[key]))
            if s["removed"] >= 4:
                bad.append(f"Lost {s['removed']} permanents: the board did not survive removal or combat.")
            if s["countered"]:
                bad.append(f"{s['countered']} spell or ability countered.")
            if s["turns"] >= 4 and not s["attacks"]:
                bad.append("Never attacked.")
            if s["out"] is not None:
                bad.append(f"Knocked out on turn {s['out']}" + (f" by {s['killedBy']}." if s["killedBy"] else "."))
            worst = max((w for w in self.swings if w["who"] == n and w["amount"] < 0), key=lambda w: -w["amount"], default=None)
            if worst:
                bad.append(f"Biggest blow: {-worst['amount']} damage on turn {worst['turn']}" + (f" from {worst['source']}." if worst["source"] else "."))
            favourite = sorted(s["cast"], key=lambda c: -s["cast"][c])[:5]
            result = "Winner" if n in won else f"Out on turn {s['out']}" if s["out"] is not None else "Lost" if self.winner is not None else "Still in"
            out.append({"name": n, "deck": self.decks.get(n, ""), "commander": s["commander"], "result": result, "prevailed": good, "failed": bad,
                        "stats": {"Turns": s["turns"], "Lands": s["lands"], "Spells": s["spells"], "Abilities": s["abilities"], "Cards drawn": s["draws"],
                                  "Attacks": s["attacks"], "Damage dealt": s["dealt"], "Damage taken": s["taken"], "Permanents lost": s["removed"]},
                        "life": s["life"], "cast": favourite})
        return sorted(out, key=lambda x: (x["result"] != "Winner", -x["stats"]["Damage dealt"]))

    def read(self, since: int = 0) -> dict:
        with self.lock:
            return {"entries": self.entries[max(0, since):], "total": len(self.entries), "report": self.report(), "winner": self.winner,
                    "turn": self.turn}
