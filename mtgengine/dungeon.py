"""The Deck Dungeon: one deck plays real games against other decks again and again.

Each round the current best list (the champion) and a changed list (the challenger) meet the same tables.
The challenger replaces the champion only if it places clearly better. Opponents that keep beating the deck
are invited back more often. Games are played by the engine's AI, so results say how the deck does in the
AI's hands; a few games are a small sample and the screen says so.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import deckbuild
from .xmbridge import BRIDGE, XMageBridge

US = "AI1"
GAME_LIMIT = 6 * 60      # seconds before a stuck or endless game is called on life totals
PHONE_LIMIT = 20 * 60    # a phone thinks several times slower
_job = None
_lock = threading.Lock()


def workers() -> int:
    if XMageBridge.spawner:      # Android: one engine besides the table's
        return 1
    return max(1, min(6, (os.cpu_count() or 4) // 2))


def play(paths: list[str], first: int, slot: int, stop: threading.Event) -> dict | None:
    """One four-AI game with our deck in the first seat."""
    b = XMageBridge(None, paths, skills=[2, 2, 2, 2])
    b.heap, b.first, b.quick = "1536m", first, True
    seen, hand = set(), []

    def watch(ev):
        if ev.get("t") != "state":
            return
        me = next((p for p in ev.get("players", []) if p.get("name") == US), None)
        if not me or me.get("lost"):
            return
        hand[:] = [c["name"] for c in me.get("hand", [])]
        seen.update(hand)
        seen.update(p["name"] for p in ev.get("battlefield", []) if p.get("ctrl") == me["id"] and not p.get("token"))

    b.watch = watch
    if not XMageBridge.spawner:
        run = BRIDGE / "dungeon" / f"w{slot}"
        if not (run / "db").exists() and (BRIDGE / "run" / "db").exists():
            run.parent.mkdir(exist_ok=True)
            shutil.copytree(BRIDGE / "run" / "db", run / "db")
        run.mkdir(parents=True, exist_ok=True)
        b.run_dir = run
    b.start()
    start = time.time()
    try:
        while b.ended is None and time.time() - start < (PHONE_LIMIT if XMageBridge.spawner else GAME_LIMIT) and not stop.is_set():
            time.sleep(0.5)
    finally:
        b.stop()
    if stop.is_set():
        return None
    ended = b.ended or {}
    story = b.story
    winner = str(ended.get("winner") or "")
    if winner and "backend stopped" not in winner:
        story.end(winner)
    stats = story.stats
    me = stats.get(US)
    if not me or (story.turn < 4 and me["out"] is None):
        return {"failed": " ".join((ended.get("stderr") or b.stderr_tail)[-3:])[:300] or "the game did not start"}
    names = [f"AI{i + 1}" for i in range(len(paths))]
    life = {p["name"]: p.get("life", 0) for p in (b.state or {}).get("players", [])}
    won = bool(re.search(rf"\b{US}\b", winner))
    if won:
        score = 1.0
    elif me["out"] is not None:         # placing: how many others fell before us
        score = 0.6 * sum(1 for n in names[1:] if stats.get(n, {}).get("out") is not None and stats[n]["out"] < me["out"]) / 3
    else:                               # unfinished: by life among those still standing
        alive = [n for n in names if stats.get(n, {}).get("out") is None]
        score = 0.6 * sum(1 for n in names[1:] if life.get(n, 0) < life.get(US, 0)) / 3 if alive else 0.0
    killer = me["killedBy"].split("'")[0]
    victor = next((n for n in names[1:] if re.search(rf"\b{n}\b", winner)), killer if killer in names[1:] else None)
    if not victor and not won:
        victor = max(names[1:], key=lambda n: (stats.get(n, {}).get("out") is None, life.get(n, 0)))
    abilities = sum(1 for e in story.entries if e["kind"] == "ability" and e["who"] == US and e.get("card") in me["commander"])
    return {"won": won, "score": score, "turns": me["turns"], "seen": seen, "cast": dict(me["cast"]), "stuck": list(hand),
            "lands": {e["card"] for e in story.entries if e["kind"] == "land" and e["who"] == US},
            "missed": sum(1 for t in me["missed"] if t <= 24), "victor": victor, "killed_by": me["killedBy"],
            "removed": me["removed"], "commander_abilities": abilities, "finished": bool(winner) and "backend" not in winner}


def diagnose(commander: str, deck: dict, games: list[dict]) -> list[dict]:
    """What keeps going wrong, in words, with the kind of card that would help."""
    n = len(games)
    if not n:
        return []
    out = []
    add = lambda text, need=None: out.append({"text": text, "need": need})
    screwed = sum(1 for g in games if g["missed"] >= 2)
    if screwed / n >= 0.35:
        add(f"Fell behind on lands in {screwed} of {n} games.", "lands")
    casts = sum(sum(g["cast"].values()) for g in games) / n
    turns = sum(g["turns"] for g in games) / n
    if turns >= 4 and casts / turns < 0.9:
        add(f"Only {casts:.1f} spells in {turns:.1f} turns on average: too slow or too expensive.", "ramp")
    cmd = deckbuild.parts(commander)
    uncast = sum(1 for g in games if not any(c in g["cast"] for c in cmd))
    if uncast / n >= 0.4:
        add(f"The commander never reached the table in {uncast} of {n} games.", "ramp")
    if sum(g["removed"] for g in games) / n >= 6:
        add("The board keeps being destroyed.", "draw")
    combat = sum(1 for g in games if not g["won"] and "combat" in g["killed_by"])
    if combat / n >= 0.4:
        add(f"Beaten down by attacks in {combat} of {n} games.", "removal")
    if casts and sum(len(g["stuck"]) for g in games) / n <= 1:
        add("The hand runs empty.", "draw")
    text = " ".join((deckbuild.card(c) or {}).get("text", "") for c in cmd).lower()
    if (":" in text or "deals combat damage to a player" in text) and not sum(g["commander_abilities"] for g in games):
        add("The AI never used the commander's ability, so these results may undersell the deck. Play it yourself to judge.")
    return out


def card_report(deck: dict, games: list[dict]) -> dict:
    out = {}
    for name in deck:
        front = name.split(" // ")[0]
        drawn = [g for g in games if name in g["seen"] or front in g["seen"]]
        used = sum(1 for g in drawn if name in g["cast"] or front in g["cast"] or name in g["lands"] or front in g["lands"])
        stuck = sum(1 for g in drawn if name in g["stuck"] or front in g["stuck"])
        if drawn:
            out[name] = {"drawn": len(drawn), "used": used, "stuck": stuck, "wins": sum(1 for g in drawn if g["won"])}
    return out


def _is_land(name: str) -> bool:
    c = deckbuild.card(name)
    return bool(c) and "Land" in c["type"].split("//")[0]


def missing_shared(deck: dict, shared: dict) -> list[str]:
    """Cards that other decks with this commander agree on and this list lacks, most agreed first."""
    have = {n.split(" // ")[0] for n in deck}
    return sorted((n for n in shared if n.split(" // ")[0] not in have), key=lambda n: (-shared[n], n))


def mutate(commander: str, deck: dict, games: list[dict], findings: list[dict], banned: set, rng: random.Random, size: int = 4,
           shared: dict | None = None, others: int = 0, ledger: dict | None = None):
    """Swap the cards that did least for ones that answer the diagnosis."""
    ctx = deckbuild.Context(commander, deck)
    report = card_report(deck, games)

    def worth(name):
        c = deckbuild.card(name)
        v = ctx.judge(c)["score"] if c else 0
        r = report.get(name)
        if r:
            v += 6 * r["used"] / r["drawn"] - 5 * r["stuck"] / r["drawn"] - 3
        if others >= 3:                 # what other players of this commander keep, we are slow to cut
            v += 9 * (shared or {}).get(name, 0) / others - (1.5 if name not in (shared or {}) else 0)
        e = (ledger or {}).get(name)
        if e and e["drawn"] >= 8:       # over many games: do we place better when we draw it?
            v += 12 * (e["score"] / e["drawn"] - ledger[""]["score"] / ledger[""]["drawn"])
        return v + rng.random() * 3

    spells = [n for n in deck if not _is_land(n) and n not in banned]
    cuts = sorted(spells, key=worth)[:size]
    needs = [f["need"] for f in findings if f["need"]]
    adds: list[str] = []
    if "lands" in needs:
        lands = sum(q for n, q in deck.items() if _is_land(n))
        if lands < 40:
            basics = [n for n in ("Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes") if n in deck]
            if basics:
                adds += [max(basics, key=lambda n: deck[n])] * min(2, len(cuts))
    proven = [n for n in missing_shared(deck, shared or {}) if n not in banned and n not in adds and deckbuild.playable(n)
              and not _is_land(n)]
    if proven and len(adds) < len(cuts):       # about half the changes come from other people's decks
        pool = proven[:14]
        weights = [shared[n] for n in pool]
        for _ in range(max(1, (len(cuts) - len(adds) + 1) // 2)):
            if not pool:
                break
            k = rng.choices(range(len(pool)), weights)[0]
            adds.append(pool.pop(k))
            weights.pop(k)
    for category in [x for x in needs if x != "lands"] + ["synergy", "all"]:
        if len(adds) >= len(cuts):
            break
        found = deckbuild.suggest(commander, category, deck, [], 0, limit=30)["cards"]
        pool = [c["name"] for c in found if c["name"] not in deck and c["name"] not in banned and c["name"] not in adds
                and deckbuild.playable(c["name"])]
        if pool:
            take = min(2, len(cuts) - len(adds))
            adds += rng.sample(pool[:10], min(take, len(pool[:10])))
    cuts = cuts[:len(adds)]
    new = dict(deck)
    for n in cuts:
        new[n] -= 1
        if not new[n]:
            del new[n]
    for n in adds:
        new[n] = new.get(n, 0) + 1
    return new, cuts, adds


class Job:
    def __init__(self, commander: str, cards: dict, rounds: int, games: int, pool: dict):
        self.commander, self.cards, self.rounds, self.games = commander, dict(cards), rounds, games
        self.pool = pool                      # opponent name -> deck file
        self.shared, self.others = {}, 0
        self.ledger = {"": {"drawn": 0, "score": 0.0}}
        self.began = time.time()
        self.stop = threading.Event()
        self.rng = random.Random()
        self.dir = Path(tempfile.mkdtemp(prefix="horde-dungeon-"))
        self.opponents = {n: {"games": 0, "beat": 0} for n in pool}
        self.status = {"running": True, "phase": "Entering the dungeon…", "done": 0, "total": games * (1 + 2 * rounds) if rounds >= 0 else 0, "per": games, "round": 0,
                       "rounds": rounds, "log": [], "history": [], "findings": [], "cards": {}, "best": dict(cards), "original": dict(cards),
                       "commander": commander, "score": None, "start_score": None, "workers": workers(), "failed": 0, "error": ""}

    def write(self, name: str, deck: dict) -> str:
        p = self.dir / f"{name}.txt"
        p.write_text(deckbuild.deck_text(self.commander, deck), encoding="utf-8")
        return str(p)

    def tables(self) -> list[tuple]:
        """(three opponents, who starts) for each game of a round; bullies come back more often."""
        out = []
        for i in range(self.games):
            left = list(self.pool)
            chosen = []
            while len(chosen) < 3:
                weights = [1 + 3 * self.opponents[n]["beat"] / max(1, self.opponents[n]["games"]) for n in left] if left else []
                if not left:
                    left, weights = list(self.pool), [1] * len(self.pool)
                pick = self.rng.choices(left, weights)[0]
                chosen.append(pick)
                left.remove(pick)
            out.append((chosen, i % 4))
        return out

    def series(self, path: str, tables: list[tuple], label: str) -> list[dict]:
        results, queue = [], list(tables)
        lock = threading.Lock()

        def work(slot):
            while not self.stop.is_set():
                with lock:
                    if not queue:
                        return
                    opp, first = queue.pop()
                try:
                    r = play([path] + [self.pool[n] for n in opp], first, slot, self.stop)
                except Exception as e:
                    r = {"failed": repr(e)}
                if r is None:
                    return
                with lock:
                    self.status["done"] += 1
                    if self.status["total"]:        # second looks add games beyond the first estimate
                        self.status["total"] = max(self.status["total"], self.status["done"])
                    if r.get("failed"):
                        self.status["failed"] += 1
                        self.status["error"] = r["failed"]
                        continue
                    results.append(r)
                    for i, n in enumerate(opp):
                        self.opponents[n]["games"] += 1
                        self.opponents[n]["beat"] += r["victor"] == f"AI{i + 2}"
                    self.status["log"] = (self.status["log"] + [f"{label}: {'won' if r['won'] else 'lost'} on turn {r['turns']} "
                                          f"against {', '.join(opp)}"])[-40:]

        threads = [threading.Thread(target=work, args=(k,), daemon=True) for k in range(self.status["workers"])]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return results

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.status["error"] = repr(e)
            self.status["phase"] = "The dungeon collapsed: " + repr(e)
        finally:
            self.status["running"] = False
            if self.status["done"]:
                self.save_report()
            shutil.rmtree(self.dir, ignore_errors=True)

    def note(self, games: list[dict]):
        """Keep count, over every list tried, of how we placed in the games where each card turned up."""
        for g in games:
            self.ledger[""]["drawn"] += 1
            self.ledger[""]["score"] += g["score"]
            for name in g["seen"]:
                e = self.ledger.setdefault(name, {"drawn": 0, "score": 0.0})
                e["drawn"] += 1
                e["score"] += g["score"]

    def community(self):
        self.status["phase"] = "Reading other decks with this commander"
        try:
            r = deckbuild.references(self.commander, deep=True)
        except Exception as e:
            self.status["community_error"] = repr(e)
            return
        self.others = r.get("n", 0)
        self.shared = {n: k for n, k in r.get("freq", []) if k >= 2 and deckbuild.playable(n)}
        self.status.update(others=self.others, community_error=r.get("error", ""))

    def save_report(self):
        try:
            report().parent.mkdir(parents=True, exist_ok=True)
            report().write_text(json.dumps({**self.view(), "running": False}), encoding="utf-8")
        except OSError:
            pass

    def _run(self):
        st = self.status
        self.community()
        avg = lambda g: sum(x["score"] for x in g) / len(g)
        champion, banned, record = self.cards, set(), []
        st["phase"] = "Measuring your deck as it is"
        record = self.series(self.write("champion", champion), self.tables(), "Your deck")
        self.note(record)
        if not record:
            st["phase"] = "No game could be played." if not self.stop.is_set() else "Stopped."
            return
        st.update(score=round(avg(record), 3), start_score=round(avg(record), 3), findings=diagnose(self.commander, champion, record),
                  cards=card_report(champion, record))
        st["history"].append(self.summary(0, record, [], [], True))
        r = 0
        while not self.stop.is_set() and (self.rounds < 0 or r < self.rounds):
            r += 1
            st["round"] = r
            st["missing"] = [(n, self.shared[n]) for n in missing_shared(champion, self.shared)[:14]]
            challenger, cuts, adds = mutate(self.commander, champion, record, st["findings"], banned, self.rng,
                                            self.rng.choice((2, 3, 4, 5)), self.shared, self.others, self.ledger)
            if not adds:                # everything tried once: allow second chances
                if not banned:
                    break
                banned.clear()
                continue
            tables = self.tables()
            st["phase"] = f"Round {r}: your best list faces its rivals"
            old = self.series(self.write("champion", champion), tables, "Best so far")
            st["phase"] = f"Round {r}: trying {len(adds)} changes"
            new = self.series(self.write("challenger", challenger), tables, "Challenger")
            if self.stop.is_set() or not old or not new:
                break
            self.note(old + new)
            kept = avg(new) > avg(old) + 0.05
            if kept:        # one good batch is often luck: it has to win again at fresh tables before it replaces anything
                st["phase"] = f"Round {r}: making the changes prove it a second time"
                again = self.tables()
                old2 = self.series(self.write("champion", champion), again, "Best so far")
                new2 = self.series(self.write("challenger", challenger), again, "Challenger")
                if self.stop.is_set() or not old2 or not new2:
                    break
                self.note(old2 + new2)
                old, new = old + old2, new + new2
                kept = avg(new) > avg(old) + 0.05 and avg(new2) > avg(old2)
            st["history"].append(self.summary(r, new, cuts, adds, kept, old))
            if kept:
                champion, record = challenger, new
                banned.update(cuts)
            else:
                record = (record + old)[-4 * self.games:]
                banned.update(n for n in adds if not _is_land(n))
            st.update(best=champion, score=round(avg(record), 3), findings=diagnose(self.commander, champion, record),
                      cards=card_report(champion, record), missing=[(n, self.shared[n]) for n in missing_shared(champion, self.shared)[:14]])
            self.save_report()
        st["phase"] = "Stopped." if self.stop.is_set() else "Done."

    def summary(self, r, games, cuts, adds, kept, against=None) -> dict:
        return {"round": r, "games": len(games), "wins": sum(g["won"] for g in games), "score": round(sum(g["score"] for g in games) / len(games), 3),
                "against": None if against is None else round(sum(g["score"] for g in against) / len(against), 3),
                "against_wins": None if against is None else sum(g["won"] for g in against), "out": cuts, "in": adds, "kept": kept}

    def view(self) -> dict:
        hours = max(1e-6, (time.time() - self.began) / 3600)
        rivals = sorted(({"name": n, **v} for n, v in self.opponents.items() if v["games"]), key=lambda x: -x["beat"] / x["games"])
        return {**self.status, "rivals": rivals, "rate": round(self.status["done"] / hours), "history": self.status["history"][-30:]}


def start(commander: str, cards: dict, rounds: int = 3, games: int = 4) -> dict:
    global _job
    with _lock:
        if _job and _job.status["running"]:
            return {"error": "The dungeon is already running."}
        a = deckbuild.analyze(commander, cards)
        if a.get("error"):
            return {"error": a["error"]}
        if a["total"] != 100 or a["problems"]:
            return {"error": (a["problems"] or [f"The dungeon needs a full 100 card deck; this has {a['total']}. Try “Finish it for me”."])[0]}
        missing = [n for n in deckbuild.parts(commander) + list(cards) if not deckbuild.playable(n)]
        if missing:
            return {"error": f"The game engine does not have {missing[0]}."}
        mine = " + ".join(deckbuild.parts(commander))
        pool = {d["id"]: str(BRIDGE / "decks" / f"{d['id']}.txt") for d in deckbuild.saved_decks()
                if not (d["mine"] and d["commander"] == mine)}
        if not pool:
            return {"error": "There are no other decks to fight."}
        _job = Job(commander, cards, max(-1, min(int(rounds), 100)), max(2, min(int(games), 60)), pool)
        threading.Thread(target=_job.run, daemon=True).start()
        return {"ok": True}


def report() -> Path:
    return BRIDGE / "dungeon" / "last_report.json"


def status() -> dict:
    if _job:
        return _job.view()
    try:                        # the last run's findings outlive a restart
        return json.loads(report().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"running": False, "none": True}


def stop() -> dict:
    if _job:
        _job.stop.set()
    return {"ok": True}
