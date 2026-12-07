"""Command-line client: sit at a 4-player Commander table against AI opponents with a tutor.

    python -m mtgengine.cli                      # you: Brimaz tokens vs 3 bundled AI decks
    python -m mtgengine.cli --deck krenko_goblins
    python -m mtgengine.cli --auto               # watch four AIs play (no input needed)
    python -m mtgengine.cli --decks              # list bundled decks
    python -m mtgengine.cli --import-url https://archidekt.com/decks/<id>
"""
from __future__ import annotations

import argparse
import asyncio
import random
import sys

from .agents import Agent
from .ai import TableAI
from .decks import Deck, deck_report, fetch_archidekt, list_decks, load_deck
from .game import Game
from .render import board_text, hand_text
from .state import Action, Choice
from .tutor import Tutor

HELP = """\
Commands while it's your turn to act:
  <number>   pick that action          p / Enter   pass priority
  ?          ask the tutor for a hint   b           show the board
  h          this help                  l           last 15 log lines
  c <text>   explain a card (hand/board/graveyard)      g <term>  glossary (e.g. g trample)
  o          brief on each opponent's deck and threat   s         explain the stack
  hand       show your hand             stops       toggle stopping on opponents' turns
  tutor 0|1|2  tutor chattiness (0 off, 1 key moments, 2 beginner)      q   concede
"""


class HumanAgent(Agent):
    name = "human"

    def __init__(self, reader=None, out=print):
        self.reader = reader or self._stdin
        self.out = out
        self.tutor: Tutor = None
        self.stop_on_opponent = True
        self.shown_turn = -1
        self._pass_warned = False
        self.suggester = TableAI(0, persona="midrange")

    async def _stdin(self, prompt: str) -> str:
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(None, input, prompt)
        except EOFError:
            return "q"

    def notify(self, game, msg):
        self.out(f"  ! {msg}")

    def _flush_tutor(self):
        if self.tutor:
            for n in self.tutor.drain():
                self.out(f"\n  TUTOR: {n}\n")

    # ------------------------------------------------------------ priority
    def _wants_priority(self, g, p, legal) -> bool:
        if len(legal) == 1:
            return False
        if g.stack and g.stack[-1].ctrl is not p:
            return True
        if g.active is p:
            return g.step in ("main1", "main2") and not g.stack
        if not self.stop_on_opponent:
            return False
        return g.step in ("declare_blockers", "end_step") and any(a.kind != "pass" and a.kind != "land" for a in legal)

    async def act(self, game, p, legal):
        if not self._wants_priority(game, p, legal):
            return legal[0]
        self._flush_tutor()
        if self.shown_turn != game.turn:
            self.out("\n" + board_text(game, p))
            self.out(hand_text(game, p))
            self.shown_turn = game.turn
        while True:
            self.out(f"\n[{game.step}] Your options" + (f" (stack: {game.describe_stack()[0]})" if game.stack else "") + ":")
            for i, a in enumerate(legal):
                note = "  [engine only partly implements this card]" if a.partial and not a.dead else (
                    "  [engine can't execute this card yet]" if a.dead else "")
                self.out(f"  {i}. {a.label}{note}")
            raw = (await self.reader("> ")).strip()
            low = raw.lower()
            if low in ("", "p", "pass"):
                warn = self.tutor.check_pass(legal) if self.tutor else []
                if warn and not self._pass_warned:
                    for w in warn:
                        self.out(f"  TUTOR: {w}")
                    self.out("  (Press Enter again to pass anyway.)")
                    self._pass_warned = True
                    continue
                self._pass_warned = False
                return legal[0]
            self._pass_warned = False
            if low.isdigit() and int(low) < len(legal):
                return legal[int(low)]
            if await self._meta(low, game, p, legal):
                continue
            self.out("  Unknown command. Type h for help.")

    async def _meta(self, low, game, p, legal) -> bool:
        t = self.tutor
        if low == "h":
            self.out(HELP)
        elif low == "b":
            self.out(board_text(game, p))
        elif low == "hand":
            self.out(hand_text(game, p))
        elif low == "l":
            for _, line in game.log[-15:]:
                self.out("  " + line)
        elif low == "?":
            self.out(t.hint(legal).text() if t else "No tutor.")
        elif low.startswith("c "):
            q = low[2:].strip()
            pool = list(p.hand) + list(game.battlefield) + [o for pl in game.players for o in pl.graveyard] + list(p.command)
            hit = next((o for o in pool if q in o.name.lower()), None)
            self.out(t.explain_card(hit) if (t and hit) else f"No visible card matches '{q}'.")
        elif low.startswith("g "):
            self.out(t.explain_term(low[2:]) if t else "")
        elif low == "o":
            for q in game.opponents(p):
                self.out(t.opponent_brief(q))
        elif low == "s":
            self.out(t.explain_stack())
        elif low == "stops":
            self.stop_on_opponent = not self.stop_on_opponent
            self.out(f"  Stopping on opponents' turns: {'on' if self.stop_on_opponent else 'off'}")
        elif low.startswith("tutor "):
            try:
                t.verbosity = int(low.split()[1])
                self.out(f"  Tutor verbosity {t.verbosity}")
            except (ValueError, IndexError):
                self.out("  usage: tutor 0|1|2")
        elif low == "q":
            game.lose(p, "conceded")
            return False
        else:
            return False
        return True

    # ------------------------------------------------------------ decisions
    async def choose(self, game, p, ch: Choice):
        self._flush_tutor()
        if ch.kind == "yesno":
            while True:
                raw = (await self.reader(f"\n{ch.prompt} [y/n] ")).strip().lower()
                if raw in ("y", "yes"):
                    return [True]
                if raw in ("n", "no", ""):
                    return [False]
                if raw == "?" and self.tutor:
                    self.out("  TUTOR: when a card says 'you may', it's usually right to do it unless it costs a resource you need.")
        self.out(f"\n{ch.prompt}")
        for i, lab in enumerate(ch.labels):
            self.out(f"  {i}. {lab}")
        sug = None
        while True:
            need = f"choose {ch.min}" if ch.min == ch.max else f"choose {ch.min}-{ch.max}"
            raw = (await self.reader(f"({need}; ? for tutor suggestion) > ")).strip().lower()
            if raw == "?":
                if sug is None:
                    sug = await self.suggester.choose(game, p, ch)
                names = ", ".join(str(ch.labels[ch.options.index(x)]) for x in sug if x in ch.options) or "nothing"
                self.out(f"  TUTOR suggests: {names}")
                continue
            if raw == "" and ch.min == 0:
                return []
            try:
                idx = [int(x) for x in raw.replace(",", " ").split()]
                if all(0 <= i < len(ch.options) for i in idx) and len(set(idx)) == len(idx) and ch.min <= len(idx) <= ch.max:
                    return [ch.options[i] for i in idx]
            except ValueError:
                pass
            self.out(f"  Please enter {need} number(s) from the list.")

    async def mulligan(self, game, p):
        self.out("\n" + hand_text(game, p))
        lands = sum(1 for o in p.hand if "land" in o.d.types)
        self.out(f"  ({lands} lands in {len(p.hand)} cards. 7-card hands with 3-4 lands are the sweet spot; "
                 f"the first mulligan in Commander is free.)")
        while True:
            raw = (await self.reader("Keep this hand? [y/n] ")).strip().lower()
            if raw in ("y", "yes", ""):
                return True
            if raw in ("n", "no"):
                return False
            if raw == "?":
                keep = await self.suggester.mulligan(game, p)
                self.out(f"  TUTOR: I'd {'keep' if keep else 'mulligan'} this hand.")

    async def declare_attackers(self, game, p, cands, opps):
        self._flush_tutor()
        self.out("\n" + board_text(game, p))
        self.out("\nDeclare attackers. Your creatures that can attack:")
        for i, o in enumerate(cands):
            self.out(f"  {i}. {o.name} {game.power(o)}/{game.toughness(o)}")
        self.out("Opponents: " + ", ".join(f"{i}={q.name} (life {q.life})" for i, q in enumerate(opps)))
        while True:
            raw = (await self.reader("Attack with which? e.g. '0 2' or 'all' or 'none'; add '>N' to pick opponent "
                                     "(e.g. 'all>1'); ? for tutor > ")).strip().lower()
            if raw == "?":
                self.out(self.tutor.attack_advice(cands, opps) if self.tutor else "")
                sug = await self.suggester.declare_attackers(game, p, cands, opps)
                self.out("  TUTOR would attack with: " + (", ".join(f"{o.name}→{d.name}" for o, d in sug.items()) or "nothing"))
                continue
            if raw in ("", "none", "n"):
                return {}
            try:
                tgt = opps[0] if len(opps) == 1 else None
                if ">" in raw:
                    raw, _, ti = raw.partition(">")
                    tgt = opps[int(ti)]
                raw = raw.strip()
                if tgt is None:
                    tgt = opps[0]
                    self.out(f"  (No target given; attacking {tgt.name}.)")
                sel = cands if raw == "all" else [cands[int(x)] for x in raw.replace(",", " ").split()]
                return {o: tgt for o in sel}
            except (ValueError, IndexError):
                self.out("  Couldn't parse that.")

    async def declare_blockers(self, game, p, attackers, blockers):
        self._flush_tutor()
        self.out("\n" + board_text(game, p))
        self.out("\nYou're being attacked by:")
        for i, a in enumerate(attackers):
            tag = f"  [commander: you've taken {p.cmd_damage[a.id]}/21]" if a.is_commander else ""
            self.out(f"  {i}. {a.name} {game.power(a)}/{game.toughness(a)} ({a.controller.name}){tag}")
        self.out("Your possible blockers:")
        for i, b in enumerate(blockers):
            self.out(f"  {i}. {b.name} {game.power(b)}/{game.toughness(b)}")
        while True:
            raw = (await self.reader("Blocks as 'blocker>attacker' pairs, e.g. '0>1 2>1'; Enter for none; ? for tutor > ")).strip().lower()
            if raw == "?":
                self.out(self.tutor.block_advice(attackers, blockers) if self.tutor else "")
                sug = await self.suggester.declare_blockers(game, p, attackers, blockers)
                self.out("  TUTOR would block: " + (", ".join(f"{b.name}→{a.name}" for b, a in sug.items()) or "nothing"))
                continue
            if raw in ("", "none"):
                return {}
            try:
                out = {}
                for pair in raw.replace(",", " ").split():
                    b, _, a = pair.partition(">")
                    out[blockers[int(b)]] = attackers[int(a)]
                return out
            except (ValueError, IndexError):
                self.out("  Couldn't parse that.")


def pick_ai_decks(human_deck: Deck, rng: random.Random, n=3) -> list:
    all_decks = [load_deck(p) for p in list_decks()]
    others = [d for d in all_decks if d.commanders and human_deck.commanders and d.commanders[0].name != human_deck.commanders[0].name]
    rng.shuffle(others)
    return others[:n]


async def play(args) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    rng = random.Random(args.seed)
    if args.import_url:
        human_deck = fetch_archidekt(args.import_url)
    else:
        human_deck = load_deck(args.deck)
    if human_deck.issues:
        print("Deck problems:")
        for i in human_deck.issues:
            print("  -", i)
        if not args.force:
            return 1
    ai_decks = pick_ai_decks(human_deck, rng)
    seats = []
    if args.auto:
        a = TableAI(rng.random(), delay=args.delay)
        seats.append({"name": "Alex", "agent": a, "deck": human_deck})
    else:
        human = HumanAgent()
        seats.append({"name": args.name, "agent": human, "deck": human_deck})
    for name, d in zip(["Blake", "Casey", "Drew"], ai_decks):
        seats.append({"name": name, "agent": TableAI(rng.random(), delay=args.delay), "deck": d})

    shown = {"n": 0}

    def echo(line):
        if args.quiet and not (line.startswith("[Judge]") or "***" in line or "━━━" in line):
            return
        print(line)

    game = Game(seats, seed=args.seed, echo=echo, max_turns=args.max_turns)
    print("=== MTG Commander table ===")
    for s in seats:
        print(f"  {s['name']:6} {s['deck'].name}  [{s['deck'].colors_str()}] ({s['deck'].archetype})")
    if not args.auto:
        human.tutor = Tutor(game, game.players[0], verbosity=args.tutor)
        print("\nYou are the first seat. Type h for help any time you're asked for an action. "
              "The tutor watches silently and speaks when something important happens (or when you type ?).\n")
    winner = await game.run()
    print("\nGame over." + (f" Winner: {winner.name}" if winner else " No winner (turn limit)."))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Play Commander against AI opponents with a tutor.")
    ap.add_argument("--deck", default="brimaz_tokens", help="bundled deck name or path to a .txt decklist")
    ap.add_argument("--import-url", help="import your deck from an Archidekt URL")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--name", default="Player", help="your name at the table")
    ap.add_argument("--auto", action="store_true", help="AI plays your seat too (spectate)")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds an AI 'thinks' per decision")
    ap.add_argument("--tutor", type=int, default=1, choices=[0, 1, 2], help="tutor chattiness")
    ap.add_argument("--quiet", action="store_true", help="only print turn banners/judge/results")
    ap.add_argument("--max-turns", type=int, default=240)
    ap.add_argument("--force", action="store_true", help="play even if the deck has legality issues")
    ap.add_argument("--decks", action="store_true", help="list bundled decks and exit")
    args = ap.parse_args(argv)
    if args.decks:
        for p in list_decks():
            d = load_deck(p)
            r = deck_report(d)
            print(f"{p.stem:18} {d.name[:48]:48} [{d.colors_str()}] {d.archetype:8} engine-coverage "
                  f"{r['fully_implemented']}/{r['fully_implemented'] + r['partial']} cards")
        return 0
    return asyncio.run(play(args))


if __name__ == "__main__":
    sys.exit(main())
