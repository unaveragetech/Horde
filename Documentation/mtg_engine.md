# Horde Commander Engine (`mtgengine`)

A rules-enforcing Magic: The Gathering **Commander** engine with async AI opponents and an
observer tutor. Pure Python standard library (no third-party runtime dependencies), so it can be
ported to Android (see [Porting](#porting-to-android)).

```powershell
python -m mtgengine.scryfall          # once: builds mtgengine/data/oracle.db (35,892 Oracle cards, ~25 MB download)
python -m mtgengine.cli               # play: you (Brimaz tokens) vs 3 AI decks, with the tutor
python -m mtgengine.cli --deck krenko_goblins --tutor 2
python -m mtgengine.cli --auto --quiet --seed 3     # watch four AIs play
python -m mtgengine.cli --import-url https://archidekt.com/decks/<id>   # play any public Archidekt deck
python -m mtgengine.cli --decks       # list bundled decks + how much of each the engine understands
python -m pytest tests/test_mtgengine.py
```

## The table

| Seat | Role |
|---|---|
| 1 (you) | A `HumanAgent` (CLI) - or any client that implements `Agent`. |
| 2-4 | `TableAI` seats, each with a *different real deck* and strategy. |
| Engine | The rules referee / judge. Agents only **propose**; every action is validated. |
| Tutor | **Not a player.** Watches the event stream and reads the board only through *your* `Eye`, so it knows what you know. |

Bundled decks (`mtgengine/decklists/*.txt`) are real community lists pulled from Archidekt by
`python -m mtgengine.tools.fetch_decks` (it picks, per commander, the most-viewed legal list the
engine understands best). Each file carries `# strategy:` and `# tip:` lines that the AI personality,
and the tutor's opponent briefs (`o` in the CLI) use. Source URL is in each file's header.

## Architecture

```
scryfall.py   Oracle bulk data -> oracle.db   (the Horde catalog has no mana cost / P/T / identity)
cards.py      CardDef, ManaCost, mana-payment solver
abilities.py  Oracle-text interpreter -> Ability/Effect/Trigger/Static objects (template parser)
state.py      Obj, Player, StackItem, Action, Choice, IllegalAction
game.py       zones, characteristics, SBA, triggers, turn structure, priority loop
actions.py    legal-action generation, casting, activating, targeting, payment
effects.py    resolution + effect primitives (damage, draw, destroy, tokens, search, counters...)
combat.py     attackers, blockers, first strike, trample, deathtouch, lifelink, menace, commander damage
eye.py        the only window AI/tutor have onto the game (public info + own hand)
ai.py         Planner (scores actions, shared with tutor) + TableAI (async agent)
tutor.py      hints, glossary, card explainer, opponent briefs, unsolicited commentary
decks.py      parse / validate (Commander rules) / Archidekt import
render.py     text board + `view_dict()` JSON for a graphical client
cli.py        terminal client
```

### Async design

`Game.run()` is a coroutine. Whenever a player gets priority the engine computes `legal_actions(p)` and
`await`s `agent.act(...)`. The same goes for targets, modes, discards, searches, mulligans, attackers and
blockers (`agent.choose / declare_attackers / declare_blockers`). AI seats `await` a (configurable)
think delay and are consulted at **every** priority pass - including during your turn - so they really do
react: counter a spell on the stack, kill an attacker at instant speed, or use removal at your end step.
A GUI client just implements the same five coroutines.

### The engine is the judge

* Illegal proposals raise `IllegalAction` with a plain-language ruling and CR number
  (`[Judge] ... can't be declared as an attacker (508.1)`), and the agent is asked again.
* Cards the engine can't fully run are flagged. Instants/sorceries it can't execute at all are never
  offered; partially supported cards carry `[engine only partly implements]` and the judge announces it
  when they resolve.
* Effect resolution is fault-tolerant: an exception in one effect is logged to `game.errors` and the
  game continues; the test suite asserts `errors == []`.

## Rules implemented (with Comprehensive Rules references)

| Area | Implemented |
|---|---|
| Setup (103, 903.6-7) | 40 life, command zone, random first player, **London mulligan with the free first mulligan**, starting player draws |
| Turn structure (500-514) | untap, upkeep, draw, main 1, combat (5 steps), main 2, end, cleanup (discard to 7, damage wears off, "until end of turn" ends) |
| Priority & stack (117, 405, 608) | APNAP priority, LIFO stack, responses, resolution, fizzling when all targets are illegal, counterspells ("unless pays" too) |
| Casting (601) | timing (sorcery vs instant/flash), modes, X, targets, auras, cost = base + commander tax - reductions, auto mana payment incl. hybrid / Phyrexian |
| Mana (106, 605) | per-color payment solver, mana abilities (lands, rocks, dorks, Treasure, painlands, "any color in commander's identity"), pool empties each step |
| Lands (305) | one per turn, main phase, empty stack; tapped / shock / check / fast / bond-land replacement effects |
| Triggers (603) | ETB, dies, leaves, attacks, combat damage, cast, upkeep/end step/etc, lifegain, draw; APNAP ordering; target choice on stack entry |
| SBA (704) | 0 life, empty-library draw, 10 poison, **21 commander damage**, lethal damage, deathtouch, 0 toughness, legend rule, +1/-1 annihilation, loyalty 0, unattached auras, tokens cease to exist |
| Combat (506-511) | summoning sickness (302.6), haste, vigilance, defender, flying/reach, menace, protection, first/double strike, trample, deathtouch, lifelink, multiple blockers, attacks at a chosen opponent |
| Commander (903) | command zone casting, **tax {2} per previous cast**, return-to-command-zone replacement, color identity, singleton and 100-card legality checks |
| Elimination (800.4) | a player who loses leaves the game with their permanents, spells and tokens; last one standing wins |
| Ward / hexproof / shroud (702) | ward as a trigger that counters unless paid; hexproof & shroud in targeting |

## How the AI plays (`ai.py`)

Archetype comes from the deck file (`aggro`, `tokens`, `ramp`, `midrange`, `control`).

* **Hidden information:** AI code reads the world only through `Eye` (public board, graveyards, life,
  command zones, *its own* hand). `test_ai_and_tutor_only_read_the_world_through_eye` fails if
  `ai.py`/`tutor.py` ever touch another player's hand or library.
* **Mulligan** on land count and cheap plays. **Land choice** by colors the hand needs; taplands when it
  doesn't hurt the curve.
* **Casting**: ramp first (scaled by how many lands it has), curve out creatures, commander as soon as
  affordable, removal aimed at the highest-threat permanent (damage spells check lethal), sweepers only when
  behind on board, creatures cast after combat to hide information (not for aggro/tokens), card draw with
  spare mana.
* **Control decks hold up counterspells** and spend them only on spells worth countering; instant-speed
  removal is used at end of turn or when facing lethal.
* **Attacks**: weighs blockers (can I be killed? is it a fair trade?), keeps blockers home when the
  crack-back is dangerous, and picks a victim *politically*: damage that gets through, who is weakest,
  who is the table's biggest threat, and who attacked it (grudges).
* **Blocks**: good blocks first, fair trades, chump only when in danger or when a commander has dealt
  ~18+ commander damage.

AIs are heuristic, not search-based; they play like a sensible but fallible pod-mate.

## The tutor (`tutor.py`)

Commands in the CLI: `?` hint (ranked suggestions with reasons), `h` help, `c <card>` explain a card (+ keyword
glossary + whether the engine fully supports it), `g <term>` glossary, `s` explain the stack, `o` brief on
every opponent (their deck's strategy, cards you've seen, threat level), `tutor 0|1|2` chattiness. Inside
attack/block prompts `?` shows attack/block planning and what a good player would do. It also warns before
you waste your turn (e.g. pass with an unplayed land) and comments unprompted on key moments (first
counterspell/sweeper/ramp, commander damage nearing 21, low life, being attacked).

## Honest limitations

The card interpreter is a **template parser** over Oracle text, not a full rules engine.

* Over all 32,643 Commander-legal Oracle cards: **26.8% are fully implemented** (was 20.3% at the start of the
  coverage push); about 89% can be cast / enter play, many with only part of their text working. Measure it with
  `python -m mtgengine.tools.coverage 100`, which ranks the unparsed clause shapes by how many cards each would unlock.
* Added in the coverage push: activation restrictions (sorcery speed, once each turn, your turn only), `can't block /
  attack / be blocked / be countered`, must-attack, landwalk, exalted, regeneration shields, O-Ring style
  "exile until ~ leaves the battlefield", proliferate, monarch, gain control, "may pay {X}. If you do", look-at-top-N,
  and a wider trigger grammar (blocked, dealt damage, unblocked, enchanted/equipped creature attacks / dies / deals
  combat damage, "second spell each turn", "when you cast ~", combined events like "enters or attacks").
* Still not implemented: copy effects, extra turns/phases, transform/DFC back faces, day/night, flashback/kicker/
  alternative and additional costs, vehicles/crew, delayed triggers, damage prevention, `becomes tapped` triggers,
  initiative/energy, choose-a-creature-type, planeswalkers as attack targets, a full layer system (only additive
  P/T and keyword grants), and numbered keywords (bushido, toxic, modular, soulshift).
* Cost modifiers: self-reduction ("costs {N} less if ..."), typed/coloured/subtype reduction, taxes (Thalia-style),
  kicker (asked at cast time; "if it was kicked" effects), flashback (cast from the graveyard, exiled afterwards),
  and "you may sacrifice/discard/pay life. If you do, ...".
* Conditional statics ("during your turn, ~ has first strike", "as long as you control a Zombie, ~ gets +1/+1") are
  re-evaluated against live game state (`Game.cond_ok`).
* **XMage class-model port (`mtgengine/xm/`)**. XMage (MIT, Java) defines every card with reusable ability, effect,
  cost, condition, target and filter classes. We keep the XMage checkout outside the repo and port its *model*:
  * `jparse.py` reads XMage card constructors (99.8% of its ~32.8k card files parse; the rest are flagged, never guessed).
  * `translate.py` is the class registry: each XMage class we know (draw/damage/boost/destroy/tokens/counters,
    triggered/activated/static/mana/keyword abilities, conditions, filters and predicates, intervening-if, kicker,
    cycling, ETB counters...) maps onto this engine's Ability/Effect/Trigger/Static objects. **Any unknown class,
    argument shape, chain call or predicate raises `Unsupported`**, so a card is only taken over when every piece is understood.
  * `python -m mtgengine.xm.build` translates every card it can into `mtgengine/data/xm_overlay.pkl` (5.6k cards today)
    and writes `xm_reasons.json`: the ranked list of XMage classes still to port. The engine needs neither Java nor
    the XMage sources at run time - ship the pickle with the Android build.
  * `parse_card` prefers the XMage translation when one exists. Where both readings exist they agree on ~98.5% of
    cards; the rest are mostly template-parser mistakes (e.g. dual lands whose mana ability lives in reminder text,
    "you may discard. If you do..." read as a forced discard).
  * Also ported: Sagas (lore counters, chapter triggers, sacrifice after the last chapter), planeswalker loyalty
    abilities, library search, look-at-the-top-and-pick, and additional casting costs (sacrifice / discard / life).
  * Engine support added for it: conditions evaluated against live state (`Game.cond_ok`), intervening-if on triggers
    and on resolution, activation conditions, OR-filters, counter kinds, ETB counters of any kind.
  * `python -m mtgengine.tools.xmage_index` / `xmage_gap` rank primitives by how many failing cards each blocks.
* The long tail is intrinsic: the remaining unparsed text is ~23,000 distinct clause shapes. XMage (Java, MIT) has ~32k
  hand-written cards and is the best reference for which mechanics exist; it can't run inside this stdlib-only engine.
* Simplifications: mana is paid automatically (no manual tapping or floating mana beyond effects); combat
  damage is assigned automatically among blockers (lethal first, in order of power); the commander replacement
  effect is always applied.
* The engine tracks "Turn N" per player-turn; "Round" = every seat has gone once.

Raising coverage is an incremental job in `abilities.py`: run `python -m mtgengine.tools.fetch_decks`
(prints coverage), or list unparsed ability text for a deck with `deck_report(...)`, add a pattern, and add a test.

## Porting to Android

* The engine is stdlib-only Python and UI-agnostic. `render.view_dict(game, player)` returns the
  hidden-information-safe JSON a client draws; `Action`/`Choice` are what a touch UI answers.
* Options, in order of effort: **Kivy + Buildozer** (Python on device, write a touch `Agent` implementing
  `act/choose/declare_attackers/declare_blockers/mulligan`), **Chaquopy** (embed this package in a native
  Kotlin app; call `Game.run()` on a background coroutine and bridge `Agent` to the UI thread), or a local
  HTTP/WebSocket wrapper if you prefer a web front-end in a WebView.
* Ship `oracle.db` (13.6 MB) inside the APK instead of calling `scryfall.sync()` on first launch; decks are
  plain text and `fetch_archidekt` works anywhere with network access.
* Card art isn't used by the engine; the Horde catalog already stores `scryfall_id` per printing for images.

## Tests (`tests/test_mtgengine.py`)

Rules tests (timing, summoning sickness, flying/menace blocks, deathtouch, first strike, trample, lifelink,
commander tax/damage/zone return, legend rule, hexproof, counterspells on the stack, London mulligan, deck
legality), fuzz games with random agents, full AI-pod games on the real decks, determinism per seed, hidden-info
checks, and a scripted human + tutor game through the real CLI agent. A few of these were mutation-checked
(breaking the rule makes the test fail).

## XMage backend (bridge/)

XMage's Java engine is the rules backend (stack, layers, combat, state-based actions, commander). Python owns the
table UI, tutor and decks.

- `bridge/` - Maven project (JDK 17+, built against a local XMage 1.4.63 install in `~/.m2`). `HordeBridge` seats four
  Commander decks; `BridgePlayer` is the human seat and relays every decision (mulligan, priority, targets,
  attackers/defender, blockers, yes/no) as JSON; `Snapshot` emits the table (turn order, phase/step, priority,
  stack top-first, battlefield with printed -> current P/T, continuous effects in layer order, combat groups).
  Opponents' hands and libraries are counts only. AIs are XMage `ComputerPlayer7`.
- `bridge/decks/*.txt` - XMage plain-text lists (`SB: 1 <commander>`), generated from `mtgengine/decklists`.
- `mtgengine/xmbridge.py` - spawns the JVM, reads snapshots/asks, writes answers.
- `mtgengine/xmtutor.py` - observer tutor: explains the phase, stack order (LIFO), active layers (CR 613), suggests
  plays, and quotes Wizards' rulings for cards in play (from `data/oracle.db`). It never acts.
- `mtgengine/xmweb.py` + `web/index.html` - local table: `python -m mtgengine.xmweb --human brimaz_tokens`
  (`--human none` to watch four AIs). Animations: turn banner + TURN/PRIORITY badges on a seat ring, phase track,
  stack objects slide in and resolve top-first with a "resolves next" marker, layer panel groups effects 1 -> 7
  and flashes new ones, creatures show printed -> current P/T.

Decisions relayed to the human seat: mulligan, priority, targets (incl. starting player, discard, sacrifice),
card picks from zones (searches), divided damage/counters, X and other amounts, named choices, modal spell modes,
trigger ordering, replacement-effect ordering (CR 616.1), attackers/defender/blockers, yes/no. UI extras: concede,
new game, elimination notice, game-over/backend-error panel, reload-safe (reload shows the latest state).

Build: `mvn -q package` in `bridge/`. First run creates `bridge/run/db` (~280 MB card database, minutes).
Do not kill a running JVM mid-scan: it truncates the DB and forces a rescan.

Android: needs a JVM (embedded or a small server); the stdlib-only pure-Python rules path is no longer the plan.
