"""Local web table for the XMage backend.  python -m mtgengine.xmweb [--human lathril] [--port 8765]

Serves the animated table, relays the human seat's answers to the JVM and answers tutor requests.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import dungeon
from .xmbridge import BRIDGE, XMageBridge
from .xmtutor import advise, rulings_for, _db
from .deckinfo import deck_detail, search_cards
from . import deckbuild
import re
import time
import urllib.error
import urllib.parse
import urllib.request

IMGDIR = Path(__file__).parent / "data" / "imgcache"
_img_lock = threading.Lock()
_last_fetch = [0.0]
_missing: set = set()


def deck_list() -> list[dict]:
    out = []
    for f in sorted((BRIDGE / "decks").glob("*.txt")):
        cmd = []
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.startswith("SB:"):
                cmd.append(re.sub(r"^SB:\s*\d+\s*", "", ln).strip())
        out.append({"id": f.stem, "commander": " + ".join(cmd)})
    return out


def rules_search(q: str, limit: int = 40) -> list[dict]:
    """Comprehensive Rules lookup: by rule number prefix (613, 702.19) or by words."""
    q = q.strip()
    if not q:
        return []
    c = _db()
    if re.fullmatch(r"\d{3}(\.\d+[a-z]?)?\.?", q):
        rows = c.execute("select rule,text from cr where rule like ? order by rule limit ?", (q.rstrip(".") + "%", limit)).fetchall()
    else:
        words = [w for w in re.split(r"\s+", q) if w]
        cond = " and ".join("text like ?" for _ in words)
        rows = c.execute(f"select rule,text from cr where {cond} order by rule limit ?", [f"%{w}%" for w in words] + [limit]).fetchall()
    return [{"rule": r, "text": t} for r, t in rows]


DEFAULT_CFG = {"human": False, "life": 40, "seats": [{"deck": "random", "skill": 3} for _ in range(4)]}


def make_config(cfg: dict, decks: list[str]) -> tuple:
    """Resolve 'random' picks without duplicates; returns (human_deck, ai_decks, skills, life)."""
    seats = (cfg.get("seats") or DEFAULT_CFG["seats"])[:4]
    chosen = [x["deck"] for x in seats if x.get("deck") in decks]
    free = [d for d in decks if d not in chosen]
    random.shuffle(free)
    names, skills = [], []
    for x in seats:
        d = x.get("deck")
        names.append(d if d in decks else free.pop())
        skills.append(int(x.get("skill", 3)))
    if cfg.get("human"):
        return names[0], names[1:], skills, int(cfg.get("life", 40))
    return None, names, skills, int(cfg.get("life", 40))


def card_info(name: str) -> dict:
    """Oracle data for the inspector: from the local oracle db (offline), plus a few rulings."""
    try:
        c = _db()
        row = c.execute("select * from oracle where name = ? collate nocase", (name,)).fetchone()             or c.execute("select * from oracle where name like ? collate nocase limit 1", (name + " //%",)).fetchone()
        if not row:
            return {"name": name, "found": False}
        cols = [d[0] for d in c.execute("select * from oracle limit 0").description]
        r = dict(zip(cols, row))
        return {"name": r["name"], "found": True, "cost": r["mana_cost"], "type": r["type_line"], "text": r["oracle_text"],
                "pt": f"{r['power']}/{r['toughness']}" if r["power"] is not None else "", "loyalty": r["loyalty"],
                "keywords": r["keywords"], "rulings": rulings_for(r["name"], 4)}
    except Exception as e:
        return {"name": name, "found": False, "error": str(e)}


def download_image(url: str):
    """Bytes of a card image, or None when there is no such card.  The Android app replaces this."""
    req = urllib.request.Request(url, headers={"User-Agent": "HordeMTGViewer/1.0", "Accept": "image/*"})
    try:
        return urllib.request.urlopen(req, timeout=15).read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def image_url(name: str, version: str) -> str:
    """The picture's address on cards.scryfall.io, from the card id in the local database."""
    try:
        c = _db()
        row = (c.execute("select scryfall_id from oracle where name = ? collate nocase", (name,)).fetchone()
               or c.execute("select scryfall_id from oracle where name like ? collate nocase limit 1", (name + " //%",)).fetchone())
    except Exception:
        return ""
    i = str(row[0] or "") if row else ""
    return f"https://cards.scryfall.io/{version}/front/{i[0]}/{i[1]}/{i}.jpg" if re.fullmatch(r"[0-9a-f-]{36}", i) else ""


def card_image(name: str, version: str):
    """Scryfall image, cached on disk (the polite way: one request per card, <=10/s, identifying UA)."""
    version = version if version in ("normal", "art_crop", "small") else "normal"
    key = re.sub(r"[^A-Za-z0-9]+", "_", name)[:80] + "_" + version + ".jpg"
    f = IMGDIR / key
    if f.exists():
        return f.read_bytes()
    if (name, version) in _missing:
        return None
    with _img_lock:
        if f.exists():
            return f.read_bytes()
        wait = 0.12 - (time.time() - _last_fetch[0])
        if wait > 0:
            time.sleep(wait)
        url = "https://api.scryfall.com/cards/named?" + urllib.parse.urlencode({"exact": name, "format": "image", "version": version})
        try:
            data = None
            direct = image_url(name, version)
            if direct:
                data = download_image(direct)
            if data is None:
                data = download_image(url)
            if data is None:
                _missing.add((name, version))
                return None
            IMGDIR.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            return data
        except Exception as e:
            print(f"card image {name!r} not fetched: {e}", file=sys.stderr)    # offline: try again next time
            return None
        finally:
            _last_fetch[0] = time.time()

WEB = Path(__file__).parent / "web"


def make_handler(holder: dict, token: str = ""):
    """`token` locks the server to one client (on a phone every app can reach 127.0.0.1)."""
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _allowed(self) -> bool:
            if not token or f"horde={token}" in (self.headers.get("Cookie") or ""):
                return True
            if self.path == f"/?k={token}":
                self.send_response(302)
                self.send_header("Set-Cookie", f"horde={token}; Path=/; HttpOnly; SameSite=Strict")
                self.send_header("Location", "/")
                self.end_headers()
                return False
            self.send_response(403)
            self.end_headers()
            return False

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _guard(self, handle):
            try:
                handle()
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass
            except (KeyError, ValueError, TypeError, AttributeError) as e:
                self._json({"error": f"bad request: {type(e).__name__}"}, 400)

        def do_GET(self):
            if self._allowed():
                self._guard(self._get)

        def do_POST(self):
            if self._allowed():
                self._guard(self._post)

        def _get(self):
            path, _, qs = self.path.partition("?")
            q = dict(p.split("=", 1) for p in qs.split("&") if "=" in p)
            if path in ("/", "/index.html"):
                body = (WEB / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/poll":
                bridge = holder["b"]
                r = bridge.poll(int(q.get("since", 0)))
                r["gen"] = holder.get("gen", 0)
                r["tally"] = holder.get("tally", "")
                self._json(r)
            elif path == "/story":
                last = holder.get("last_story")
                story = last if q.get("which") == "last" and last else holder["b"].story
                r = story.read(int(q.get("since", 0)))
                r["hasLast"] = bool(last)
                self._json(r)
            elif path == "/config":
                self._json({"decks": deck_list(), "cfg": holder["cfg"], "running": {"human": holder["b"].human_deck, "ai": holder["b"].ai_decks, "skills": holder["b"].skills}})
            elif path == "/rules":
                self._json({"rules": rules_search(urllib.parse.unquote_plus(q.get("q", "")))})
            elif path in ("/learn.js", "/coach.js", "/play.js", "/lesson.js", "/decks.js", "/fx.js", "/build.js", "/theme.css", "/mobile.js", "/mobile.css", "/apkship_update.js", "/sound.js", "/popups.js", "/update.js", "/boot.js", "/auto.js", "/story.js"):
                body = (WEB / path[1:]).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/css; charset=utf-8" if path.endswith(".css") else "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            elif path.startswith("/sounds/"):
                # optional recordings that replace synthesised cues (see web/sound.js)
                name = urllib.parse.unquote(path[len("/sounds/"):])
                f = WEB / "sounds" / name
                if not re.fullmatch(r"[\w .()-]+\.(json|mp3|ogg|wav|m4a)", name) or not f.is_file():
                    self._json({"error": "not found"}, 404)
                    return
                body = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json" if name.endswith(".json") else "audio/mpeg")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/deck":
                self._json(deck_detail(q.get("id", "")))
            elif path == "/search":
                self._json({"cards": search_cards(urllib.parse.unquote_plus(q.get("q", "")))})
            elif path == "/dungeon/status":
                self._json(dungeon.status())
            elif path == "/build/decks":
                deckbuild.warm()
                self._json({"decks": deckbuild.saved_decks()})
            elif path == "/build/load":
                self._json(deckbuild.load_deck(q.get("id", "")))
            elif path == "/build/commanders":
                self._json({"cards": deckbuild.search_commanders(urllib.parse.unquote_plus(q.get("q", "")))})
            elif path == "/build/partners":
                self._json({"cards": deckbuild.partners_for(urllib.parse.unquote_plus(q.get("commander", "")), urllib.parse.unquote_plus(q.get("q", "")))})
            elif path == "/build/profile":
                self._json(deckbuild.profile(urllib.parse.unquote_plus(q.get("commander", ""))))
            elif path == "/build/refs":
                self._json(deckbuild.references(urllib.parse.unquote_plus(q.get("commander", ""))))
            elif path == "/card":
                self._json(card_info(urllib.parse.unquote_plus(q.get("name", ""))))
            elif path == "/img":
                data = card_image(urllib.parse.unquote_plus(q.get("name", "")), q.get("v", "normal"))
                if data is None:
                    self.send_response(404); self.end_headers(); return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(data)
            elif path == "/tutor":
                b = holder["b"]
                self._json({"tips": advise(b.state, b.ask)})
            else:
                self._json({"error": "not found"}, 404)

        def _post(self):
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n) or b"{}")
            bridge = holder["b"]
            if self.path == "/answer":
                self._json({"ok": bridge.answer(data["id"], data.get("choice", []), bool(data.get("auto")), str(data.get("optin", "")))})
            elif self.path == "/dungeon/start":
                r = dungeon.start(data.get("commander", ""), data.get("cards", {}), data.get("rounds", 3), data.get("games", 4))
                if r.get("ok") and XMageBridge.spawner:     # a phone has room for one game at a time
                    bridge.stop()
                    bridge.ask, bridge.paused = None, "Your game was closed so the Deck Dungeon can use the engine."
                self._json(r)
            elif self.path == "/dungeon/stop":
                self._json(dungeon.stop())
            elif self.path == "/restart":
                if XMageBridge.spawner and dungeon.status().get("running"):
                    dungeon.stop()
                if data.get("cfg"):
                    holder["cfg"] = data["cfg"]
                if bridge.story.turn:
                    holder["last_story"] = bridge.story
                bridge.stop()
                holder["b"] = holder["new"]()
                holder["gen"] = holder.get("gen", 0) + 1
                self._json({"ok": True})
            elif self.path == "/build/analyze":
                self._json(deckbuild.analyze(data.get("commander", ""), data.get("cards", {}), data.get("freq") or [], data.get("n", 0)))
            elif self.path == "/build/suggest":
                self._json(deckbuild.suggest(data.get("commander", ""), data.get("category", "all"), data.get("cards", {}), data.get("freq"), data.get("n", 0),
                                             data.get("q", ""), data.get("kind", ""), data.get("maxcmc"), data.get("sort", "fit"),
                                             min(200, int(data.get("limit", 36)))))
            elif self.path == "/build/related":
                self._json(deckbuild.related(data.get("commander", ""), data["name"], data.get("cards", {}), data.get("freq") or [], data.get("n", 0)))
            elif self.path == "/build/compare":
                self._json(deckbuild.compare_cards(data.get("commander", ""), data["names"], data.get("cards", {}), data.get("freq") or [], data.get("n", 0)))
            elif self.path == "/build/deckcompare":
                self._json(deckbuild.compare_decks(data.get("commander", ""), data.get("cards", {}), data["deck"]))
            elif self.path == "/build/complete":
                self._json(deckbuild.complete(data.get("commander", ""), data.get("cards", {}), data.get("freq") or [], data.get("n", 0)))
            elif self.path == "/build/next":
                self._json(deckbuild.next_pick(data.get("commander", ""), data.get("cards", {}), data.get("theme", ""), data.get("skip") or [],
                                               data.get("freq") or [], data.get("n", 0)))
            elif self.path == "/build/theme":
                self._json({"cards": deckbuild.theme_commanders(data.get("theme", ""))})
            elif self.path == "/build/compare-many":
                self._json(deckbuild.compare_many(data.get("decks") or []))
            elif self.path == "/build/import":
                self._json(deckbuild.import_text(data.get("text", "")))
            elif self.path == "/build/basics":
                self._json(deckbuild.basics_for(data["commander"], data.get("cards", {})))
            elif self.path == "/build/save":
                self._json(deckbuild.save(data.get("title", ""), data["commander"], data.get("cards", {})))
            elif self.path == "/concede":
                bridge.concede()
                self._json({"ok": True})
            else:
                self._json({"error": "not found"}, 404)
    return H


def spectate(holder, pause):
    """Back-to-back games with a running scoreboard of which deck wins."""
    import time
    wins, games, counted = {}, 0, None
    while True:
        time.sleep(1)
        b = holder["b"]
        if b.ended is None or b.stopped or holder["cfg"].get("human") or not (holder.get("loop") or holder["cfg"].get("loop")):
            continue
        if b is counted:
            continue
        counted = b
        games += 1
        w = str(b.ended.get("winner") or "no winner")
        import re
        m = re.search(r"AI(\d)", w)
        if m and int(m.group(1)) <= len(b.ai_decks):
            w = b.ai_decks[int(m.group(1)) - 1]
        elif "draw" in w.lower():
            w = "draw"
        wins[w] = wins.get(w, 0) + 1
        top = sorted(wins.items(), key=lambda kv: -kv[1])[:6]
        holder["tally"] = f"{games} games · " + " · ".join(f"{k} {v}" for k, v in top)
        time.sleep(pause)
        if holder["b"] is not b:
            continue
        holder["last_story"] = b.story
        b.stop()
        holder["b"] = holder["new"]()
        holder["gen"] += 1


def start_server(port: int, human: str | None = "lathril", java: str = "java", token: str = "",
                 loop: bool = False, pause: float = 10.0):
    """Start the first game and return (server, holder); the caller runs serve_forever()."""
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    cfg["human"] = human is not None
    if human:
        cfg["seats"][0]["deck"] = human

    def new():
        decks = sorted(p.stem for p in (BRIDGE / "decks").glob("*.txt"))   # includes decks built since start
        h, ai, skills, life = make_config(holder["cfg"], decks)
        b = XMageBridge(h, ai, java=java, skills=skills, life=life)
        b.start()
        return b

    holder = {"new": new, "gen": 0, "tally": "", "cfg": cfg, "loop": loop}
    holder["b"] = new()
    threading.Thread(target=spectate, args=(holder, pause), daemon=True).start()
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(holder, token)), holder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--human", default="lathril", help="deck for your seat, or 'none' to watch four AIs")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--java", default="java")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--loop", action="store_true", help="spectator mode: start the next game automatically")
    ap.add_argument("--pause", type=float, default=10.0, help="seconds to show a finished game before the next")
    a = ap.parse_args()
    human = None if a.human == "none" else a.human
    srv, holder = start_server(a.port, human, a.java, loop=a.loop, pause=a.pause)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Table: {url}   you: {human}")
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        holder["b"].stop()


if __name__ == "__main__":
    main()
