"""Python client for the XMage rules backend (bridge/): spawns the JVM and talks JSON lines.

The JVM owns the rules (stack, layers, combat, SBAs, commander). This side only reads snapshots and
answers the human seat's decisions, so the UI, tutor and personas stay plain Python.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from .chronicle import Chronicle

ROOT = Path(__file__).resolve().parent.parent
# HORDE_BRIDGE moves decks/database to a writable folder (the Android app does this).
BRIDGE = Path(os.environ["HORDE_BRIDGE"]) if os.environ.get("HORDE_BRIDGE") else ROOT / "bridge"


class XMageBridge:
    run_dir = None      # working folder (card database); games started side by side each need their own
    heap = "3g"
    noise: list | None = None   # set to a list to keep engine error lines
    first = 0           # which seat takes the first turn
    quick = False       # simulation: shallow AI, the game ends when the first seat is out
    watch = None        # sees every event (the Deck Dungeon reads hands with it)
    spawner = None      # replaces the `java` subprocess where there is none (Android): spawner(args) -> Popen-like

    def __init__(self, human_deck: str | None, ai_decks: list[str], java: str = "java", keep: int = 600,
                 skills: list[int] | None = None, life: int = 40, max_ahead: int = 14):
        self.human_deck, self.ai_decks, self.java, self.keep = human_deck, ai_decks, java, keep
        self.skills, self.life, self.max_ahead = skills or [], life, max_ahead
        self.fetched = 0            # highest event seq the client has asked for
        self.last_poll = 0.0        # when the client last polled (backpressure only applies to a live viewer)
        self.stopped = False
        self.paused = ""            # why the table was closed on purpose (the Dungeon on a phone)
        self.proc = None
        self.lock = threading.Lock()
        self.events: list[dict] = []
        self.base = 0                 # absolute seq of events[0]
        self.state: dict | None = None
        self.ask: dict | None = None
        self.ended: dict | None = None
        self.stderr_tail: list[str] = []
        ais = list(ai_decks)
        seats = {f"AI{i + 1}": d for i, d in enumerate(ais)}
        if human_deck:
            seats["You"] = human_deck
        self.story = Chronicle(seats)

    def _deck(self, name: str) -> str:
        p = BRIDGE / "decks" / (name if name.endswith(".txt") else name + ".txt")
        if not p.exists():
            raise FileNotFoundError(p)
        return str(p)

    def _args(self) -> list[str]:
        args = ["--life", str(self.life)]
        if self.quick:
            args += ["--quick", "--turns", "80"]
        if self.first:
            args += ["--first", str(self.first)]
        if self.skills:
            args += ["--skills", ",".join(str(x) for x in self.skills)]
        if self.human_deck:
            args += ["--human", "You", self._deck(self.human_deck)]
        return args + [self._deck(d) for d in self.ai_decks]

    def _listen(self):
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    def start(self):
        if XMageBridge.spawner:
            self.proc = XMageBridge.spawner(self._args())
            self._listen()
            return
        run = self.run_dir or BRIDGE / "run"
        run.mkdir(exist_ok=True)
        jar = BRIDGE / "target" / "horde-xmage-bridge-1.2.jar"
        if not jar.exists():
            raise FileNotFoundError(f"{jar} - build it with `mvn -q package` in bridge/")
        sep = ";" if os.name == "nt" else ":"
        cp = sep.join([str(jar), str(BRIDGE / "target" / "lib" / "*")])
        cmd = [self.java, f"-Xmx{self.heap}", "-cp", cp, "horde.HordeBridge"] + self._args()
        self.proc = subprocess.Popen(cmd, cwd=run, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self._listen()

    def _note(self, line: str):
        if self.noise is not None and len(self.noise) < 400 and ("Exception" in line or "ERROR" in line or line.lstrip().startswith("at ")):
            self.noise.append(line.strip()[:300])

    def _read_err(self):
        for line in self.proc.stderr:
            self._note(line)
            self.stderr_tail = (self.stderr_tail + [line.rstrip()])[-30:]

    def _read(self):
        for line in self.proc.stdout:
            line = line.strip()
            if not line.startswith("{"):
                self._note(line)
                self.stderr_tail = (self.stderr_tail + [line])[-30:]
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                t = ev.get("t")
                if t == "state":
                    self.state = ev
                elif t == "ask":
                    self.ask = ev
                elif t == "end":
                    self.ended = ev
                self.events.append(ev)
                try:
                    if self.watch:
                        self.watch(ev)
                    if t == "state":
                        self.story.state(ev)
                    elif t == "end":
                        self.story.end(str(ev.get("winner") or ""))
                except Exception as e:      # the story must never stop the game
                    self.stderr_tail = (self.stderr_tail + [f"story: {e!r}"])[-30:]
                if len(self.events) > self.keep:
                    drop = len(self.events) - self.keep
                    self.events = self.events[drop:]
                    self.base += drop
            # backpressure: don't let the AIs race far ahead of what the viewer has actually been shown
            while (not self.stopped and time.time() - self.last_poll < 6
                   and (self.base + len(self.events)) - self.fetched > self.max_ahead and ev.get("t") not in ("ask", "end")):
                time.sleep(0.05)
        with self.lock:
            if self.ended is None and not self.stopped:     # a game we closed ourselves did not crash
                self.ended = {"t": "end", "winner": "backend stopped", "stderr": self.stderr_tail}

    def poll(self, since: int):
        self.last_poll = time.time()
        self.fetched = max(self.fetched, since)
        with self.lock:
            start = max(0, since - self.base)
            evs = self.events[start:]
            return {"events": evs, "seq": self.base + len(self.events), "ask": self.ask,
                    "ended": self.ended, "dropped": since < self.base, "paused": self.paused}

    def answer(self, ask_id: int, choice: list[int], auto: bool = False, optin: str = ""):
        with self.lock:
            if not self.ask or self.ask.get("id") != ask_id:
                return False
            asked, self.ask = self.ask, None
        if asked.get("kind") != "priority" or any(0 <= c < len(asked.get("options", [])) for c in choice):
            labels = [o["label"] for o in asked.get("options", [])]
            self.story.decision(asked.get("prompt", ""), [labels[c] for c in choice if 0 <= c < len(labels)])
        msg = {"t": "answer", "id": ask_id, "choice": choice}
        if auto:
            msg["auto"] = True
        msg["optin"] = ",".join(k for k in ("draw", "untap", "mana", "pass") if k in optin.split(","))
        self.proc.stdin.write(json.dumps(msg, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()
        return True

    def concede(self):
        try:
            self.proc.stdin.write('{"t":"concede"}\n')
            self.proc.stdin.flush()
        except Exception:
            pass

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
