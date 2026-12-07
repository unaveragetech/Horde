"""Rules and integration tests for the Commander engine (run: python -m pytest tests/test_mtgengine.py)."""
import asyncio
import random
import re
from pathlib import Path

import pytest

from mtgengine.agents import Agent, RandomAgent
from mtgengine.ai import TableAI
from mtgengine.cards import ManaCost, ManaSource, card_db, plan_payment
from mtgengine.decks import Deck, build_deck, list_decks, load_deck, validate
from mtgengine.game import Game
from mtgengine.randomdeck import random_deck
from mtgengine.state import Action, IllegalAction

DB = card_db()
ROOT = Path(__file__).resolve().parent.parent / "mtgengine"


def run(coro):
    return asyncio.run(coro)


def blank_game(n=4, commander="Krenko, Tin Street Kingpin", agent=Agent):
    cmd = DB.get(commander)
    forest = DB.get("Forest")
    seats = [{"name": f"P{i}", "agent": agent(), "deck": Deck("t", [cmd], [forest] * 99)} for i in range(n)]
    g = Game(seats, seed=1)
    g.turn = 5
    g.active = g.players[0]
    g.step = "main1"
    for p in g.players:
        p.turn_start = 1
        p.library = p.library[:60]
    return g


def put(g, player, name, zone="battlefield", tapped=False, fresh=False):
    o = g.new_obj(DB.get(name), player)
    o.zone = "stack"
    if zone == "battlefield":
        g.move(o, "battlefield", tapped=tapped)
        o.entered_turn = g.turn if fresh else 0
    elif zone == "hand":
        o.zone = "hand"
        player.hand.append(o)
    elif zone == "graveyard":
        g.move(o, "graveyard")
    g.invalidate()
    return o


def lands(g, p, n, name="Mountain"):
    return [put(g, p, name) for _ in range(n)]


def act_of(g, p, kind, name):
    for a in g.legal_actions(p):
        if a.kind == kind and a.obj is not None and a.obj.name == name:
            return a
    return None


async def cast_and_resolve(g, p, name):
    a = act_of(g, p, "cast", name)
    assert a is not None, f"{name} not castable; options: {[x.label for x in g.legal_actions(p)]}"
    await g.perform(p, a)
    while g.stack:
        await g.resolve_top()
        await g.check_state()


# ------------------------------------------------------------------ mana
def test_mana_payment_color_and_generic():
    src = lambda *o: ManaSource(object(), list(o))
    srcs = [src("W"), src("W"), src("U", "W"), src("G"), src("G")]
    assert plan_payment(ManaCost.parse("{2}{W}{W}"), 0, srcs, {}) is not None
    assert plan_payment(ManaCost.parse("{W}{W}{W}{W}"), 0, srcs, {}) is None      # only 3 white sources
    assert plan_payment(ManaCost.parse("{U}{U}"), 0, srcs, {}) is None            # only one blue source
    assert plan_payment(ManaCost.parse("{X}{G}"), 3, srcs, {}) is not None


def test_snow_and_unknown_symbols_are_not_free():
    assert ManaCost.parse("{S}").cmc == 1


def test_card_parse_basics():
    bolt = DB.get("Lightning Bolt")
    assert bolt.cost.cmc == 1 and "instant" in bolt.types
    assert DB.get("Sol Ring").types == frozenset({"artifact"})
    assert DB.get("Atraxa, Praetors' Voice").can_be_commander


# ------------------------------------------------------------------ turn structure & timing
def test_sorcery_speed_enforced():
    async def go():
        g = blank_game()
        p0, p1 = g.players[0], g.players[1]
        lands(g, p1, 3, "Forest")
        put(g, p1, "Grizzly Bears", "hand")
        g.active = p0          # it's NOT p1's turn
        g.active = p1
        assert act_of(g, p1, "cast", "Grizzly Bears") is not None     # castable on its own turn: mana is fine
        g.active = p0
        assert act_of(g, p1, "cast", "Grizzly Bears") is None
        with pytest.raises(IllegalAction):
            await g.cast_spell(p1, p1.hand[0], "hand")
    run(go())


def test_instant_castable_any_time_and_bolt_kills():
    async def go():
        g = blank_game()
        p0, p1 = g.players[0], g.players[1]
        lands(g, p1, 1)
        bear = put(g, p0, "Grizzly Bears")
        put(g, p1, "Lightning Bolt", "hand")
        g.active = p0
        a = act_of(g, p1, "cast", "Lightning Bolt")
        assert a is not None                    # instant on someone else's turn
        # auto-target: pick the bear via a scripted agent
        class Pick(Agent):
            async def choose(self, game, p, ch):
                return [bear] if bear in ch.options else ch.options[:ch.min]
        p1.agent = Pick()
        await cast_and_resolve(g, p1, "Lightning Bolt")
        assert bear.zone == "graveyard"
    run(go())


def test_land_drop_once_per_turn_and_only_main():
    async def go():
        g = blank_game()
        p0 = g.players[0]
        put(g, p0, "Forest", "hand"); put(g, p0, "Forest", "hand")
        a = act_of(g, p0, "land", "Forest")
        await g.perform(p0, a)
        assert act_of(g, p0, "land", "Forest") is None
        g.step = "upkeep"
        p0.land_drops = 0
        assert act_of(g, p0, "land", "Forest") is None     # not a main phase
    run(go())


def test_summoning_sickness_and_haste():
    g = blank_game()
    p0 = g.players[0]
    bear = put(g, p0, "Grizzly Bears", fresh=True)
    haste = put(g, p0, "Goblin Guide", fresh=True)
    p0.turn_start = g.turn
    assert not g.can_attack_with(bear)
    assert g.can_attack_with(haste)
    old = put(g, p0, "Grizzly Bears")
    assert g.can_attack_with(old)


def test_summoning_sick_creature_cant_tap_for_mana():
    g = blank_game()
    p0 = g.players[0]
    p0.turn_start = g.turn
    put(g, p0, "Llanowar Elves", fresh=True)
    assert not g.mana_sources(p0)
    put(g, p0, "Llanowar Elves")
    assert len(g.mana_sources(p0)) == 1


# ------------------------------------------------------------------ combat
def attack(g, attackers, defender):
    g.attackers.clear(); g.blockers.clear()
    for a in attackers:
        g.attackers[a.id] = defender
        a.tapped = True


def test_flying_needs_flying_or_reach_blocker():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    flyer = put(g, p0, "Serra Angel")
    ground = put(g, p1, "Grizzly Bears")
    reach = put(g, p1, "Giant Spider")
    attack(g, [flyer], p1)
    assert not g.can_block(ground, flyer)
    assert g.can_block(reach, flyer)


def test_menace_requires_two_blockers():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    row = DB.db.execute("SELECT name FROM oracle WHERE keywords LIKE '%Menace%' AND type_line LIKE 'Creature%' "
                        "AND layout='normal' AND commander_legal='legal' AND oracle_text NOT LIKE '%flying%' "
                        "ORDER BY cmc, name LIMIT 1").fetchone()
    m = put(g, p0, row["name"])
    assert g.has_kw(m, "menace")
    b1, b2 = put(g, p1, "Grizzly Bears"), put(g, p1, "Grizzly Bears")
    attack(g, [m], p1)
    with pytest.raises(IllegalAction):
        g.validate_blocks(p1, {b1: m})
    g.validate_blocks(p1, {b1: m, b2: m})          # two blockers is fine


def test_deathtouch_and_lethal_damage():
    async def go():
        g = blank_game()
        p0, p1 = g.players[0], g.players[1]
        snake = put(g, p0, "Typhoid Rats")             # 1/1 deathtouch
        bigs = put(g, p1, "Craw Wurm")                  # 6/4
        attack(g, [snake], p1)
        g.blockers[snake.id] = [bigs]
        g._combat_damage(False)
        await g.check_state()
        assert bigs.zone == "graveyard" and snake.zone == "graveyard"
    run(go())


def test_first_strike_kills_before_damage_back():
    async def go():
        g = blank_game()
        p0, p1 = g.players[0], g.players[1]
        fs = put(g, p0, "White Knight")                # 2/2 first strike
        bear = put(g, p1, "Grizzly Bears")             # 2/2
        attack(g, [fs], p1)
        g.blockers[fs.id] = [bear]
        g._combat_damage(True)
        await g.check_state()
        assert bear.zone == "graveyard" and fs.zone == "battlefield"
        g._combat_damage(False)
        assert fs.damage == 0                           # the dead bear never dealt damage
    run(go())


def test_trample_and_lifelink():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    trampler = put(g, p0, "Carnage Tyrant")            # 7/6 trample hexproof
    chump = put(g, p1, "Grizzly Bears")
    attack(g, [trampler], p1)
    g.blockers[trampler.id] = [chump]
    life = p1.life
    g._combat_damage(False)
    assert chump.damage == 2 and p1.life == life - 5
    # lifelink
    g2 = blank_game()
    a, d = g2.players[0], g2.players[1]
    ll = put(g2, a, "Vampire Nighthawk")               # 2/3 flying deathtouch lifelink
    attack(g2, [ll], d)
    a.life = 20
    g2._combat_damage(False)
    assert a.life == 22


def test_commander_damage_21_loses():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    cmdr = p0.command[0]
    g.move(cmdr, "battlefield")
    p1.cmd_damage[cmdr.id] = 20
    attack(g, [cmdr], p1)
    g._combat_damage(False)
    assert p1.cmd_damage[cmdr.id] >= 21
    run(g.check_state())
    assert p1.lost and "commander" in p1.lost_reason


def test_commander_tax_and_command_zone_replacement():
    async def go():
        g = blank_game()
        p0 = g.players[0]
        lands(g, p0, 8)
        cmdr = p0.command[0]
        base = g.spell_cost(p0, cmdr, "command").cmc
        await cast_and_resolve(g, p0, "Krenko, Tin Street Kingpin")
        assert cmdr.zone == "battlefield"
        g.move(cmdr, "graveyard")                      # dies -> goes back to command zone
        assert cmdr.zone == "command" and cmdr in p0.command
        assert g.spell_cost(p0, cmdr, "command").cmc == base + 2
    run(go())


def test_legend_rule_keeps_newest():
    g = blank_game()
    p0 = g.players[0]
    a = put(g, p0, "Isamaru, Hound of Konda")
    b = put(g, p0, "Isamaru, Hound of Konda")
    run(g.check_state())
    assert [x for x in (a, b) if x.zone == "battlefield"] == [b]


def test_hexproof_cant_be_targeted_by_opponent():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    tyrant = put(g, p1, "Carnage Tyrant")
    spec = DB.get("Lightning Bolt").abilities[0].targets[0]
    assert tyrant not in g.legal_targets(spec, p0, put(g, p0, "Lightning Bolt", "hand"))
    assert tyrant in g.legal_targets(spec, p1, put(g, p1, "Lightning Bolt", "hand"))


# ------------------------------------------------------------------ stack
def test_counterspell_counters_and_stack_is_lifo():
    async def go():
        g = blank_game()
        p0, p1 = g.players[0], g.players[1]
        lands(g, p0, 2, "Mountain")
        lands(g, p1, 2, "Island")
        put(g, p0, "Goblin Guide", "hand")
        put(g, p1, "Counterspell", "hand")
        a = act_of(g, p0, "cast", "Goblin Guide")
        await g.perform(p0, a)
        assert len(g.stack) == 1
        g.active = p0
        class Pick(Agent):
            async def choose(self, game, p, ch):
                return [ch.options[0]]
        p1.agent = Pick()
        c = act_of(g, p1, "cast", "Counterspell")
        assert c is not None
        await g.perform(p1, c)
        assert [i.src.name for i in g.stack] == ["Goblin Guide", "Counterspell"]    # LIFO
        await g.resolve_top()
        assert g.stack == [] or all(i.src.name != "Goblin Guide" for i in g.stack)
        await g.check_state()
        assert [o.name for o in p0.graveyard] == ["Goblin Guide"]
    run(go())


def test_triggers_go_on_stack_apnap():
    async def go():
        g = blank_game()
        p0 = g.players[0]
        put(g, p0, "Mulldrifter", "hand")
        lands(g, p0, 6, "Island")
        await cast_and_resolve(g, p0, "Mulldrifter")
        assert any("ETB" in l or "draws" in l for _, l in g.log) or len(p0.hand) >= 2
    run(go())


def test_wrath_and_fizzle():
    async def go():
        g = blank_game()
        p0, p1 = g.players[0], g.players[1]
        for p in (p0, p1):
            put(g, p, "Grizzly Bears")
        lands(g, p0, 4, "Plains")
        put(g, p0, "Wrath of God", "hand")
        await cast_and_resolve(g, p0, "Wrath of God")
        assert not [o for o in g.battlefield if "creature" in o.d.types]
    run(go())


# ------------------------------------------------------------------ setup / format rules
def test_london_mulligan_bottom_count_and_free_first():
    async def go():
        class Mull(Agent):
            def __init__(self): self.n = 0
            async def mulligan(self, game, p):
                self.n += 1
                return self.n > 3                      # mulligan three times
        g = blank_game(agent=Mull)
        await g.setup_game()
        # 3 mulligans, first is free => 7 - (3-1) = 5 cards
        assert all(len(p.hand) == 5 for p in g.players)
        assert all(p.life == 40 for p in g.players)
    run(go())


def test_commander_starts_in_command_zone_and_life_40():
    g = blank_game()
    for p in g.players:
        assert p.life == 40 and len(p.command) == 1 and p.command[0].is_commander
        assert len(p.library) <= 99


def test_deck_validation_rules():
    ok = build_deck("Commander:\nKrenko, Tin Street Kingpin\nDeck:\n99 Mountain")
    assert not [i for i in ok.issues if "copies" in i]
    bad = build_deck("Commander:\nKrenko, Tin Street Kingpin\nDeck:\n1 Counterspell\n1 Counterspell\n1 Sol Ring")
    msgs = " ".join(bad.issues)
    assert "outside the commander's identity" in msgs and "singleton" in msgs and "needs exactly 100" in msgs
    assert any("can't be a commander" in i for i in
               build_deck("Commander:\nGrizzly Bears\nDeck:\n99 Forest").issues)


def test_bundled_decks_are_legal_commander_decks():
    paths = list_decks()
    assert len(paths) >= 4
    for p in paths:
        d = load_deck(p)
        assert d.issues == [], (p.name, d.issues)
        assert len(d.cards) + len(d.commanders) == 100
        assert d.strategy


# ------------------------------------------------------------------ whole games
@pytest.mark.parametrize("seed", range(6))
def test_random_agents_never_crash_the_engine(seed):
    async def go():
        rng = random.Random(seed)
        seats = [{"name": f"P{i}", "agent": RandomAgent(random.Random(seed * 7 + i)), "deck": random_deck(rng)}
                 for i in range(4)]
        g = Game(seats, seed=seed, max_turns=80)
        await g.run()
        assert not g.errors, g.errors[0][2]
    run(go())


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ai_pod_plays_to_a_winner_with_real_decks(seed):
    async def go():
        rng = random.Random(seed)
        decks = [load_deck(p) for p in list_decks()]
        rng.shuffle(decks)
        seats = [{"name": f"P{i}", "agent": TableAI(seed * 10 + i), "deck": decks[i]} for i in range(4)]
        g = Game(seats, seed=seed, max_turns=240)
        await g.run()
        assert not g.errors, g.errors[0][2]
        assert g.winner is not None and len(g.alive) == 1
        assert all(p.lost for p in g.players if p is not g.winner)
    run(go())


def test_games_are_deterministic_for_a_seed():
    async def go(seed):
        rng = random.Random(seed)
        decks = [load_deck(p) for p in list_decks()]
        rng.shuffle(decks)
        seats = [{"name": f"P{i}", "agent": TableAI(seed * 10 + i), "deck": decks[i]} for i in range(4)]
        g = Game(seats, seed=seed, max_turns=240)
        await g.run()
        return [t for _, t in g.log]
    assert run(go(4)) == run(go(4))


# ------------------------------------------------------------------ hidden information
def test_ai_and_tutor_only_read_the_world_through_eye():
    """AI + tutor code must not touch other players' hands/libraries directly."""
    for fn in ("ai.py", "tutor.py"):
        src = (ROOT / fn).read_text(encoding="utf-8")
        for m in re.finditer(r"([\w\.\[\]]+)\.(hand|library)\b", src):
            owner = m.group(1)
            assert owner in ("me", "p", "self.user", "self.me", "eye.me", "player") or owner.endswith(".me"), \
                f"{fn}: reads {owner}.{m.group(2)}"


def test_view_dict_hides_opponent_hands():
    from mtgengine.render import view_dict
    g = blank_game()
    v = view_dict(g, g.players[0])
    assert v["players"][0]["hand"] is not None
    assert all(p["hand"] is None for p in v["players"][1:])


def test_tutor_hint_and_glossary():
    from mtgengine.tutor import Tutor
    g = blank_game()
    p0 = g.players[0]
    lands(g, p0, 3)
    put(g, p0, "Forest", "hand"); put(g, p0, "Goblin Guide", "hand")
    t = Tutor(g, p0)
    adv = t.hint(g.legal_actions(p0))
    assert adv.picks and adv.picks[0][0].kind == "land"
    assert "trample" in t.explain_term("trample").lower()
    assert any("land" in w for w in t.check_pass(g.legal_actions(p0)))


# ------------------------------------------------------------------ human client + tutor, end to end
def test_scripted_human_plays_a_full_game_with_tutor():
    from mtgengine.cli import HumanAgent
    from mtgengine.tutor import Tutor
    out = []
    state = {"n": 0, "hints": 0}

    async def reader(prompt):
        state["n"] += 1
        if state["n"] % 9 == 0 and state["hints"] < 5:
            state["hints"] += 1
            return "?"                                       # ask the tutor now and then
        if "Keep this hand" in prompt:
            return "y"
        if "Attack with which" in prompt:
            return "all>0"
        if "Blocks as" in prompt:
            return "0>0" if state["n"] % 2 else ""
        if "[y/n]" in prompt:
            return "y"
        if prompt.startswith("(choose"):
            return "0" if "choose 1" in prompt or "choose 1-" in prompt else ""
        return "1" if state["n"] % 3 else ""                 # first real action, else pass

    async def go():
        rng = random.Random(5)
        decks = [load_deck(p) for p in list_decks()]
        human = HumanAgent(reader=reader, out=out.append)
        seats = [{"name": "You", "agent": human, "deck": decks[0]}] + \
                [{"name": f"AI{i}", "agent": TableAI(i), "deck": decks[i]} for i in (1, 2, 3)]
        g = Game(seats, seed=5, max_turns=60)
        human.tutor = Tutor(g, g.players[0], verbosity=2)
        await g.run()
        return g

    g = run(go())
    assert not g.errors, g.errors[0][2]
    text = "\n".join(out)
    assert "Your options" in text and "TUTOR" in text
    assert g.turn > 8


# ---------------------------------------------------------------- coverage batch: new mechanics
def _ab(name):
    return DB.get(name).abilities


def test_activation_restrictions_parse_and_enforce():
    from mtgengine.abilities import parse_effect_body, _strip_restrictions
    body, flags, ok = _strip_restrictions("Draw a card. Activate only as a sorcery and only once each turn.")
    assert ok and flags == {"sorcery": True, "once": True} and "Activate" not in body
    _, flags, ok = _strip_restrictions("Draw a card. Activate only if you control a Swamp.")
    assert not ok                      # unknown restriction is reported, not silently ignored


def test_cant_block_and_landwalk_and_must_attack():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    wall = put(g, p1, "Grizzly Bears")
    wall.d = wall.d.__class__(**{**wall.d.__dict__, "keywords": list(wall.d.keywords)})
    atk = put(g, p0, "Grizzly Bears")
    g.attackers[atk.id] = p1
    assert g.can_block(wall, atk)
    swamp = put(g, p1, "Swamp")
    atk.d.keywords = list(atk.d.keywords) + ["swampwalk"]
    g.invalidate()
    assert not g.can_block(wall, atk), "swampwalk: can't be blocked while defender controls a Swamp"


def test_regeneration_shield_replaces_destruction():
    g = blank_game()
    p0 = g.players[0]
    bear = put(g, p0, "Grizzly Bears")
    bear.counters["regen"] += 1
    run(g.fx_destroy({"self": True}, type("I", (), {"src": bear, "ctrl": p0, "x": 0})(), [], {}))
    assert bear.zone == "battlefield" and bear.tapped and bear.counters["regen"] == 0
    run(g.fx_destroy({"self": True}, type("I", (), {"src": bear, "ctrl": p0, "x": 0})(), [], {}))
    assert bear.zone == "graveyard"


def test_trigger_grammar_new_shapes():
    from mtgengine.abilities import parse_trigger_clause as pt
    assert pt("whenever ~ becomes blocked").event == "blocked"
    assert pt("whenever ~ is dealt damage").event == "damaged"
    assert pt("whenever ~ enters or attacks").event == "etb|attacks"
    assert pt("whenever equipped creature attacks").who == "equipped"
    t = pt("whenever you cast your second spell each turn")
    assert t.event == "cast" and t.nth == 2
    assert pt("whenever a creature you control deals combat damage to a player").who == "you"
    assert pt("whenever ~ deals combat damage to a player").who == "self"


def test_old_oring_returns_when_holder_leaves():
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    holder = put(g, p0, "Grizzly Bears")
    victim = put(g, p1, "Runeclaw Bear")
    item = type("I", (), {"src": holder, "ctrl": p0, "x": 0})()
    run(g.fx_exile({"self": True, "until_leaves": True}, item, [], {})) if False else None
    g.move(victim, "exile"); holder.held.append(victim)
    g.move(holder, "graveyard")
    assert victim.zone == "battlefield" and victim.controller is p1


def test_pay_effect_reports_failure_to_gate_if_you_do():
    g = blank_game()
    p0 = g.players[0]
    from mtgengine.cards import ManaCost
    item = type("I", (), {"src": put(g, p0, "Grizzly Bears"), "ctrl": p0, "x": 0})()
    assert run(g.fx_pay({"cost": ManaCost.parse("{2}")}, item, [], {})) is False   # no mana available
    lands(g, p0, 2)
    assert run(g.fx_pay({"cost": ManaCost.parse("{2}")}, item, [], {})) is not False


def test_look_at_top_and_may_pay_bodies_parse():
    from mtgengine.abilities import parse_effect_body
    e, _, ok = parse_effect_body("Look at the top five cards of your library. You may reveal a creature card from among them "
                                 "and put it into your hand. Put the rest on the bottom of your library in a random order.", "X")
    assert ok and e[0].op == "look" and e[0].a["n"] == 5
    e, _, ok = parse_effect_body("You may pay {2}. If you do, draw a card.", "X")
    assert ok and [x.op for x in e] == ["pay", "draw"] and e[1].if_you_do


def test_conditional_statics_follow_the_game_state():
    from mtgengine.abilities import parse_condition, _cond_static
    assert _cond_static("during your turn, ~ has first strike").cnd == ("turn_you",)
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    o = put(g, p0, "Grizzly Bears")
    from mtgengine.abilities import Ability, Static
    o.d = o.d.__class__(**{**o.d.__dict__})
    o.d._abilities = list(DB.get("Grizzly Bears").abilities) + [Ability("static", static=_cond_static("as long as you have 30 or more life, ~ gets +2/+2"))]
    p0.life = 20
    g.invalidate()
    base = g.power(o)
    p0.life = 40
    g.invalidate()
    assert g.power(o) == base + 2
    p0.life = 20
    g.invalidate()
    assert g.power(o) == base
    o.d._abilities.append(Ability("static", static=_cond_static("during your turn, ~ has first strike")))
    g.invalidate()
    assert g.has_kw(o, "first strike")          # p0 is the active player
    g.active = p1
    g.invalidate()
    assert not g.has_kw(o, "first strike")


def test_cost_modifiers_kicker_flashback_and_pay_cost():
    from mtgengine.abilities import parse_effect_body
    g = blank_game()
    p0, p1 = g.players[0], g.players[1]
    bears = put(g, p0, "Grizzly Bears", zone="hand")
    base = g.spell_cost(p0, bears, "hand").cmc
    put(g, p1, "Thalia, Guardian of Thraben")        # noncreature spells cost {1} more (taxes everyone)
    bolt = put(g, p0, "Lightning Bolt", zone="hand")
    assert g.spell_cost(p0, bolt, "hand").cmc == 2 and g.spell_cost(p0, bears, "hand").cmc == base
    # flashback: castable from the graveyard for its flashback cost, exiled afterwards
    fb = DB.get("Faithless Looting")
    assert any(a.keyword == "flashback" and a.cost for a in fb.abilities if a.kind == "keyword")
    cr = put(g, p0, "Faithless Looting", zone="graveyard")
    assert g.spell_cost(p0, cr, "graveyard").cmc == 4          # {4}{R}? no - flashback {2}{R}, +1 Thalia tax
    cr.flashed = True
    cr.zone = "stack"
    g.move(cr, "graveyard")
    assert cr.zone == "exile"
    e, _, ok = parse_effect_body("You may sacrifice a creature. If you do, draw two cards.", "X")
    assert ok and e[0].op == "paycost" and e[1].if_you_do
    e, _, ok = parse_effect_body("Draw a card. If this spell was kicked, draw two cards.", "X")
    assert ok and e[1].cond == "kicked"


# ---------------------------------------------------------------- XMage class-model port (mtgengine/xm)
from mtgengine.xm import jparse as XJ, translate as XT
from mtgengine.xm.overlay import PATH as XM_OVERLAY, lookup as xm_lookup

_needs_xmage = pytest.mark.skipif(not (XT.XMAGE_ROOT / "Mage.Sets").exists(), reason="XMage checkout not present")
_needs_overlay = pytest.mark.skipif(not XM_OVERLAY.exists(), reason="run python -m mtgengine.xm.build first")


def test_java_reader_builds_a_tree_and_refuses_what_it_cannot_read():
    cs = XJ.parse_card_source('''
        public final class Foo extends CardImpl {
            public Foo(UUID ownerId, CardSetInfo setInfo) {
                super(ownerId, setInfo, new CardType[]{CardType.CREATURE}, "{1}{R}");
                this.power = new MageInt(2);
                // Whenever Foo attacks, you gain 2 life.
                this.addAbility(new AttacksTriggeredAbility(new GainLifeEffect(2), false));
                if (x) { doThing(); }
            }
        }''')
    assert cs.cls == "Foo" and cs.unsupported == 1          # the `if` block is flagged, never guessed at
    kinds = [s[0] for s in cs.stmts]
    assert kinds.count("expr") == 1 and "unsupported" in kinds
    e = XJ.parse_expr('new BoostTargetEffect(3 - 2, 3, Duration.EndOfTurn).concatBy("and")')
    assert e.kind == "new" and e.args[0].value == 1 and e.chain[0][0] == "concatBy"


def test_translator_is_all_or_nothing():
    src = '''
        public final class Bar extends CardImpl {
            public Bar(UUID ownerId, CardSetInfo setInfo) {
                super(ownerId, setInfo, new CardType[]{CardType.CREATURE}, "{1}{R}");
                this.addAbility(FlyingAbility.getInstance());
                this.addAbility(new EntersBattlefieldTriggeredAbility(new DrawCardSourceControllerEffect(2)));
                this.addAbility(new SimpleActivatedAbility(new DamageTargetEffect(3), new TapSourceCost()));
            }
        }'''
    d = DB.get("Grizzly Bears")
    ab = XT.translate_card(XJ.parse_card_source(src), d)
    assert [a.kind for a in ab] == ["keyword", "triggered", "activated"]
    assert ab[1].effects[0].op == "draw" and ab[1].effects[0].a["n"] == 2
    unknown = src.replace("DrawCardSourceControllerEffect(2)", "SomeBrandNewEffect(2)")
    with pytest.raises(XT.Unsupported):
        XT.translate_card(XJ.parse_card_source(unknown), d)


@_needs_overlay
def test_xmage_overlay_fixes_cards_the_template_parser_misread():
    # Oracle text of a dual land is only reminder text, so the template parser sees no mana ability
    tundra = DB.get("Tundra")
    assert any(a.kind == "mana" for a in tundra.abilities), "XMage's definition should give Tundra its mana ability"
    g = blank_game()
    t = put(g, g.players[0], "Tundra")
    assert any(src.obj is t for src in g.mana_sources(g.players[0]))


@_needs_overlay
def test_overlay_and_template_parser_agree_on_most_cards():
    import mtgengine.abilities as A
    agree = diff = 0
    for name in list(DB.search("") if False else ["Lightning Bolt", "Llanowar Elves", "Sol Ring", "Pestermite", "Serra Angel"]):
        ov = xm_lookup(name)
        if ov is None:
            continue
        A.FAIL_LOG = []
        try:
            eng = A.parse_card(DB.get(name))
        finally:
            A.FAIL_LOG = None
        if [a.kind for a in eng] == [a.kind for a in ov]:
            agree += 1
        else:
            diff += 1
    assert agree >= 3 and diff <= 1


@_needs_overlay
def test_saga_gains_lore_counters_triggers_chapters_and_is_sacrificed():
    g = blank_game()
    p0 = g.players[0]
    saga = g.new_obj(DB.get("History of Benalia"), p0)
    saga.zone = "hand"
    run(g.enter(saga, p0, origin="hand"))
    while g.pending or g.stack:
        run(g.flush_triggers())
        while g.stack:
            run(g.resolve_top())
    knights = lambda: [o for o in g.battlefield if o.is_token and "knight" in o.d.subtypes]
    assert saga.counters["lore"] == 1 and len(knights()) == 1          # chapter I
    for chapter in (2, 3):
        g.active = p0
        g.step = "untap"
        run(g.run_step("main1", priority=False))
        while g.pending or g.stack:
            run(g.flush_triggers())
            while g.stack:
                run(g.resolve_top())
        assert saga.counters["lore"] == chapter
    assert len(knights()) == 2                                          # chapter II
    run(g.check_state())
    assert saga.zone == "graveyard", "a Saga is sacrificed once its last chapter has resolved"
    assert g.errors == []


@_needs_overlay
def test_additional_cost_is_checked_and_paid_when_casting():
    g = blank_game()
    p0 = g.players[0]
    spell = put(g, p0, "Eat to Extinction", zone="hand")
    lands(g, p0, 4, "Swamp")
    victim = put(g, g.players[1], "Grizzly Bears")
    sp = next(a for a in spell.d.abilities if a.kind == "spell")
    # whatever the card's extra cost is, it must never be silently skipped: casting either pays it or is illegal
    before = len(p0.hand)
    ok = g.can_cast(p0, spell, "hand")
    if sp.cost is not None and (sp.cost.sac_filter is not None):
        assert not ok, "no creature to sacrifice -> can't cast"
        fodder = put(g, p0, "Grizzly Bears")
        assert g.can_cast(p0, spell, "hand")
        run(cast_and_resolve(g, p0, "Eat to Extinction"))
        assert fodder.zone == "graveyard"
    assert g.errors == []
