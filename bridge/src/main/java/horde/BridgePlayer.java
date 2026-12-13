package horde;

import mage.abilities.Ability;
import mage.abilities.ActivatedAbility;
import mage.constants.Outcome;
import mage.constants.PhaseStep;
import mage.constants.RangeOfInfluence;
import mage.game.Game;
import mage.game.permanent.Permanent;
import mage.player.ai.ComputerPlayer7;
import mage.players.Player;
import mage.target.Target;
import mage.MageObject;

import java.util.*;

/** The human seat: every decision XMage needs from this player is relayed as JSON and answered from outside. */
public class BridgePlayer extends ComputerPlayer7 {
    static int askId = 0;
    boolean autoPass = false;
    /** What the player has opted in to having done for them: draw, untap, mana, pass. Nothing until they say so. */
    Set<String> optin = new HashSet<>();
    private static final java.util.regex.Pattern OPTIN = java.util.regex.Pattern.compile("\"optin\":\"([a-z,]*)\"");

    public BridgePlayer(String name, RangeOfInfluence range, int skill) { super(name, range, skill); }
    public BridgePlayer(BridgePlayer p) { super(p); this.autoPass = p.autoPass; this.optin = new HashSet<>(p.optin); }
    @Override public BridgePlayer copy() { return new BridgePlayer(this); }

    /** options: {id, label}; returns chosen indexes; -1 means "pass / none". */
    List<Integer> ask(Game game, String kind, String prompt, List<String[]> opts, int min, int max) {
        Io.send(HordeBridge.stateLine(game, getId()));
        int id = ++askId;
        StringBuilder b = new StringBuilder("{\"t\":\"ask\",\"id\":" + id + ",\"kind\":" + J.q(kind) + ",\"prompt\":" + J.q(prompt));
        b.append(",\"min\":" + min + ",\"max\":" + max + ",\"options\":[");
        for (int i = 0; i < opts.size(); i++)
            b.append(i == 0 ? "" : ",").append("{\"i\":" + i + ",\"id\":" + J.q(opts.get(i)[0]) + ",\"label\":" + J.q(opts.get(i)[1]) + "}");
        Io.send(b.append("]}").toString());
        while (true) {
            String line = Io.read();
            if (line == null) { game.getPlayer(getId()).concede(game); return new ArrayList<>(); }
            if (line.contains("\"auto\":true")) autoPass = true;
            java.util.regex.Matcher m = OPTIN.matcher(line);
            if (m.find()) optin = new HashSet<>(Arrays.asList(m.group(1).split(",")));
            if (line.contains("\"concede\"")) { concede(game); return new ArrayList<>(); }
            if (line.contains("\"id\":" + id + ",") || line.contains("\"id\":" + id + "}")) return J.ints(line, "choice");
        }
    }

    List<Permanent> creaturesOf(Game game) {
        List<Permanent> out = new ArrayList<>();
        for (Permanent p : game.getBattlefield().getAllActivePermanents(playerId)) if (p.isCreature(game)) out.add(p);
        return out;
    }

    String name(Game g, UUID id) {
        Player p = g.getPlayer(id);
        if (p != null) return p.getName();
        MageObject o = g.getObject(id);
        return o == null ? id.toString() : o.getName();
    }

    @Override
    public boolean priority(Game game) {
        game.getState().setPriorityPlayerId(playerId);
        game.firePriorityEvent(playerId);
        List<ActivatedAbility> playable = new ArrayList<>();
        for (ActivatedAbility a : getPlayable(game, true)) if (!a.isManaAbility()) playable.add(a);
        boolean myMain = game.isActivePlayer(playerId)
                && (game.getTurnStepType() == PhaseStep.PRECOMBAT_MAIN || game.getTurnStepType() == PhaseStep.POSTCOMBAT_MAIN);
        if (!game.getStack().isEmpty() || myMain) autoPass = false;
        if ((autoPass && game.getStack().isEmpty()) || (playable.isEmpty() && optin.contains("pass"))) { pass(game); return false; }
        List<String[]> opts = new ArrayList<>();
        for (ActivatedAbility a : playable) {
            MageObject o = game.getObject(a.getSourceId());
            String cost = a.getManaCostsToPay() == null ? "" : a.getManaCostsToPay().getText();
            opts.add(new String[]{a.getId().toString(), (o == null ? "" : o.getName()) + " — " + J.strip(a.toString()) + (cost.isEmpty() ? "" : " [" + cost + "]")});
        }
        String where = playable.isEmpty() ? "Nothing you can play right now. Pass priority to continue."
                : game.getStack().isEmpty() ? "You have priority." : "Respond to the stack, or pass to let the top object resolve.";
        List<Integer> r = ask(game, "priority", where, opts, 0, 1);
        if (r.isEmpty() || r.get(0) < 0 || r.get(0) >= playable.size()) { pass(game); return false; }
        activateAbility(playable.get(r.get(0)), game);
        return true;
    }

    // ---- the chores of a turn: the player does them unless they have opted in

    @Override
    public int drawCards(int num, Ability source, Game game, mage.game.events.GameEvent originalEvent) {
        // opening hands and mulligans happen before the first step
        if (num > 0 && game.getTurnStepType() != null && !optin.contains("draw") && getLibrary().size() > 0) {
            MageObject o = source == null ? null : game.getObject(source.getSourceId());
            String what = num == 1 ? "a card" : num + " cards";
            ask(game, "draw", (o == null ? "Draw step: draw " + what : o.getName() + " has you draw " + what) + " from your library.",
                    List.<String[]>of(new String[]{"draw", "Draw " + what}), 1, 1);
        }
        return super.drawCards(num, source, game, originalEvent);
    }

    @Override
    public void untap(Game game) {
        if (!optin.contains("untap") && game.getBattlefield().getAllActivePermanents(playerId).stream().anyMatch(Permanent::isTapped))
            ask(game, "untap", "Untap step: untap your permanents.", List.<String[]>of(new String[]{"untap", "Untap all my permanents"}), 1, 1);
        super.untap(game);
    }

    @Override
    public boolean playMana(Ability ability, mage.abilities.costs.mana.ManaCost unpaid, String promptText, Game game) {
        if (optin.contains("mana")) return super.playMana(ability, unpaid, promptText, game);
        List<String[]> opts = new ArrayList<>();
        List<mage.abilities.mana.ActivatedManaAbilityImpl> moves = new ArrayList<>();
        for (Permanent p : game.getBattlefield().getAllActivePermanents(playerId))
            for (mage.abilities.mana.ActivatedManaAbilityImpl m : getUseableManaAbilities(p, mage.constants.Zone.BATTLEFIELD, game).values()) {
                moves.add(m);
                opts.add(new String[]{p.getId().toString(), p.getName() + " — " + J.strip(m.getRule())});
            }
        List<mage.constants.ManaType> pool = new ArrayList<>();
        for (mage.constants.ManaType t : mage.constants.ManaType.values())
            if (getManaPool().get(t) > 0) { pool.add(t); opts.add(new String[]{"pool", "Spend " + t.toString().toLowerCase() + " mana already in your pool"}); }
        // convoke, delve and the like have no source to tap: only then does the tutor offer to pay
        boolean tutorPays = moves.isEmpty() && pool.isEmpty();
        if (tutorPays) opts.add(new String[]{"tutor", "Let the tutor pay the rest"});
        opts.add(new String[]{"cancel", "Cancel: don't pay for this"});
        MageObject o = game.getObject(ability.getSourceId());
        List<Integer> r = ask(game, "mana", "Tap for mana to pay " + unpaid.getText() + (o == null ? "" : " for " + o.getName()) + ".", opts, 1, 1);
        int i = r.isEmpty() ? -1 : r.get(0);
        if (i >= 0 && i < moves.size()) return activateAbility(moves.get(i), game) || isInGame();
        if (i >= moves.size() && i < moves.size() + pool.size()) { getManaPool().unlockManaType(pool.get(i - moves.size())); return true; }
        if (tutorPays && i == 0) return super.playMana(ability, unpaid, promptText, game);
        return false;
    }

    @Override
    public int announceX(int min, int max, String message, Game game, Ability source, boolean isManaPay) {
        return numberAsk(game, J.strip(message), min, max);
    }

    @Override
    public boolean choosePile(Outcome outcome, String message, List<? extends mage.cards.Card> pile1, List<? extends mage.cards.Card> pile2, Game game) {
        java.util.function.Function<List<? extends mage.cards.Card>, String> names = l -> l.isEmpty() ? "(empty)" : l.stream().map(MageObject::getName).collect(java.util.stream.Collectors.joining(", "));
        List<Integer> r = ask(game, "choice", J.strip(message), List.of(new String[]{"1", "Pile 1: " + names.apply(pile1)}, new String[]{"2", "Pile 2: " + names.apply(pile2)}), 1, 1);
        return r.isEmpty() || r.get(0) == 0;
    }

    @Override
    public boolean chooseMulligan(Game game) {
        List<String[]> o = List.of(new String[]{"keep", "Keep this hand"}, new String[]{"mull", "Mulligan"});
        List<Integer> r = ask(game, "mulligan", "Keep your hand of " + getHand().size() + " cards?", o, 1, 1);
        return !r.isEmpty() && r.get(0) == 1;
    }

    @Override
    public boolean chooseUse(Outcome outcome, String message, Ability source, Game game) {
        return yesNo(game, message);
    }

    @Override
    public boolean chooseUse(Outcome outcome, String message, String secondMessage, String trueText, String falseText, Ability source, Game game) {
        return yesNo(game, J.strip(message));
    }

    boolean yesNo(Game game, String msg) {
        List<Integer> r = ask(game, "use", J.strip(msg), List.of(new String[]{"y", "Yes"}, new String[]{"n", "No"}), 1, 1);
        return !r.isEmpty() && r.get(0) == 0;
    }

    @Override
    public boolean chooseTarget(Outcome outcome, Target target, Ability source, Game game) {
        Set<UUID> poss = new LinkedHashSet<>(target.possibleTargets(playerId, source, game));
        poss.removeAll(target.getTargets());
        if (poss.isEmpty()) return target.isChosen(game) && !target.getTargets().isEmpty();
        List<UUID> ids = new ArrayList<>(poss);
        List<String[]> opts = new ArrayList<>();
        for (UUID id : ids) opts.add(new String[]{id.toString(), name(game, id)});
        int have = target.getTargets().size();
        int min = Math.max(0, target.getMinNumberOfTargets() - have), max = Math.max(1, target.getMaxNumberOfTargets() - have);
        List<Integer> r = ask(game, "target", J.strip(target.getMessage(game)), opts, min, max);
        for (int i : r) if (i >= 0 && i < ids.size()) target.addTarget(ids.get(i), source, game);
        return target.isChosen(game) && !target.getTargets().isEmpty();
    }

    @Override
    public void selectAttackers(Game game, UUID attackingPlayerId) {
        List<Permanent> can = new ArrayList<>();
        Set<UUID> defenders = game.getCombat().getDefenders();
        for (Permanent p : creaturesOf(game))
            for (UUID d : defenders) if (p.canAttack(d, game)) { can.add(p); break; }
        if (can.isEmpty()) return;
        List<String[]> opts = new ArrayList<>();
        for (Permanent p : can) opts.add(new String[]{p.getId().toString(), p.getName() + " " + p.getPower().getValue() + "/" + p.getToughness().getValue()});
        List<Integer> r = ask(game, "attackers", "Declare attackers (none = skip combat).", opts, 0, can.size());
        if (r.isEmpty()) return;
        List<UUID> dl = new ArrayList<>(defenders);
        UUID target = dl.get(0);
        if (dl.size() > 1) {
            List<String[]> dopts = new ArrayList<>();
            for (UUID d : dl) dopts.add(new String[]{d.toString(), name(game, d)});
            List<Integer> dr = ask(game, "defender", "Attack which opponent?", dopts, 1, 1);
            if (!dr.isEmpty() && dr.get(0) >= 0 && dr.get(0) < dl.size()) target = dl.get(dr.get(0));
        }
        for (int i : r) if (i >= 0 && i < can.size()) declareAttacker(can.get(i).getId(), target, game, true);
    }

    @Override
    public void selectBlockers(Ability source, Game game, UUID defendingPlayerId) {
        Set<UUID> used = new HashSet<>();
        // "You choose which creatures block": we may be answering for another player, with their creatures.
        Player defender = game.getPlayer(defendingPlayerId);
        boolean forOther = !defendingPlayerId.equals(playerId);
        for (UUID att : new ArrayList<>(game.getCombat().getAttackers())) {
            mage.game.combat.CombatGroup group = game.getCombat().findGroup(att);
            if (group == null || !defendingPlayerId.equals(group.getDefendingPlayerId())) continue;
            Permanent a = game.getPermanent(att);
            if (a == null) continue;
            List<Permanent> can = new ArrayList<>();
            for (Permanent p : game.getBattlefield().getAllActivePermanents(defendingPlayerId))
                if (p.isCreature(game) && !used.contains(p.getId()) && p.canBlock(att, game)) can.add(p);
            if (can.isEmpty()) continue;
            List<String[]> opts = new ArrayList<>();
            for (Permanent p : can) opts.add(new String[]{p.getId().toString(), p.getName() + " " + p.getPower().getValue() + "/" + p.getToughness().getValue()});
            String stats = a.getName() + " (" + a.getPower().getValue() + "/" + a.getToughness().getValue() + ")";
            List<Integer> r = ask(game, forOther ? "forceblock" : "blockers",
                    forOther ? "You choose " + defender.getName() + "'s blockers: which of their creatures block " + stats + "?" : "Block " + stats + "?",
                    opts, 0, can.size());
            for (int i : r) if (i >= 0 && i < can.size()) { used.add(can.get(i).getId()); defender.declareBlocker(defendingPlayerId, can.get(i).getId(), att, game); }
        }
    }

    @Override
    public boolean choose(Outcome outcome, Target target, Ability source, Game game) {
        return chooseTarget(outcome, target, source, game);
    }

    @Override
    public boolean choose(Outcome outcome, Target target, Ability source, Game game, Map<String, java.io.Serializable> options) {
        return chooseTarget(outcome, target, source, game);
    }

    @Override
    public boolean choose(Outcome outcome, mage.cards.Cards cards, mage.target.TargetCard target, Ability source, Game game) {
        return pickCards(cards, target, source, game);
    }

    @Override
    public boolean chooseTarget(Outcome outcome, mage.cards.Cards cards, mage.target.TargetCard target, Ability source, Game game) {
        return pickCards(cards, target, source, game);
    }

    boolean pickCards(mage.cards.Cards cards, mage.target.TargetCard target, Ability source, Game game) {
        List<mage.cards.Card> list = new ArrayList<>();
        for (mage.cards.Card c : cards.getCards(game)) if (target.canTarget(playerId, c.getId(), source, game) && !target.getTargets().contains(c.getId())) list.add(c);
        if (list.isEmpty()) return target.isChosen(game) && !target.getTargets().isEmpty();
        List<String[]> opts = new ArrayList<>();
        for (mage.cards.Card c : list) opts.add(new String[]{c.getId().toString(), c.getName()});
        int have = target.getTargets().size();
        int min = Math.max(0, target.getMinNumberOfTargets() - have), max = Math.max(1, target.getMaxNumberOfTargets() - have);
        List<Integer> r = ask(game, "cards", J.strip(target.getMessage(game)), opts, min, max);
        for (int i : r) if (i >= 0 && i < list.size()) target.addTarget(list.get(i).getId(), source, game);
        return target.isChosen(game) && !target.getTargets().isEmpty();
    }

    @Override
    public boolean chooseTargetAmount(Outcome outcome, mage.target.TargetAmount target, Ability source, Game game) {
        Set<UUID> poss = new LinkedHashSet<>(target.possibleTargets(playerId, source, game));
        if (poss.isEmpty()) return false;
        List<UUID> ids = new ArrayList<>(poss);
        List<String[]> opts = new ArrayList<>();
        for (UUID id : ids) opts.add(new String[]{id.toString(), name(game, id)});
        int total = target.getAmountRemaining();
        List<Integer> r = ask(game, "target", J.strip(target.getMessage(game)) + " (then you divide " + total + ")", opts, Math.max(1, target.getMinNumberOfTargets()), Math.min(ids.size(), Math.max(1, target.getMaxNumberOfTargets())));
        List<UUID> chosen = new ArrayList<>();
        for (int i : r) if (i >= 0 && i < ids.size()) chosen.add(ids.get(i));
        if (chosen.isEmpty()) return false;
        int left = total;
        for (int k = 0; k < chosen.size(); k++) {
            int amt = left;
            if (k < chosen.size() - 1) amt = numberAsk(game, "Amount for " + name(game, chosen.get(k)) + " (" + left + " left)", Math.min(1, left), left - (chosen.size() - 1 - k));
            target.addTarget(chosen.get(k), amt, source, game, false);
            left -= amt;
        }
        return true;
    }

    int numberAsk(Game game, String prompt, int min, int max) {
        if (max < min) max = min;
        if (max - min > 40) max = min + 40;
        List<String[]> o = new ArrayList<>();
        for (int v = min; v <= max; v++) o.add(new String[]{"" + v, "" + v});
        List<Integer> r = ask(game, "amount", prompt, o, 1, 1);
        return r.isEmpty() || r.get(0) < 0 || r.get(0) >= o.size() ? min : min + r.get(0);
    }

    @Override
    public int getAmount(int min, int max, String message, Ability source, Game game) {
        return numberAsk(game, J.strip(message), min, max);
    }

    @Override
    public boolean choose(Outcome outcome, mage.choices.Choice choice, Game game) {
        List<String[]> o = new ArrayList<>();
        List<String> keys = new ArrayList<>();
        if (choice.isKeyChoice()) { for (Map.Entry<String, String> e : choice.getKeyChoices().entrySet()) { keys.add(e.getKey()); o.add(new String[]{e.getKey(), e.getValue()}); } }
        else for (String c : choice.getChoices()) { keys.add(c); o.add(new String[]{c, c}); }
        if (o.isEmpty()) return false;
        List<Integer> r = ask(game, "choice", J.strip(choice.getMessage()), o, choice.isRequired() ? 1 : 0, 1);
        if (r.isEmpty() || r.get(0) < 0 || r.get(0) >= keys.size()) return !choice.isRequired();
        choice.setChoice(keys.get(r.get(0)));
        return true;
    }

    @Override
    public mage.abilities.Mode chooseMode(mage.abilities.Modes modes, Ability source, Game game) {
        if (modes.getMode() != null && modes.getMaxModes(game, source) == modes.getSelectedModes().size()) return modes.getMode();
        List<mage.abilities.Mode> av = new ArrayList<>();
        for (mage.abilities.Mode m : modes.getAvailableModes(source, game))
            if ((modes.isMayChooseSameModeMoreThanOnce() || !modes.getSelectedModes().contains(m.getId())) && m.getTargets().canChoose(source.getControllerId(), source, game)) av.add(m);
        if (av.isEmpty()) return null;
        if (av.size() == 1 && modes.getMinModes() >= 1) return av.get(0);
        List<String[]> o = new ArrayList<>();
        for (mage.abilities.Mode m : av) o.add(new String[]{m.getId().toString(), J.strip(m.getEffects().getText(m))});
        List<Integer> r = ask(game, "mode", "Choose a mode", o, modes.getSelectedModes().size() >= modes.getMinModes() ? 0 : 1, 1);
        if (r.isEmpty() || r.get(0) < 0 || r.get(0) >= av.size()) return null;
        return av.get(r.get(0));
    }

    @Override
    public mage.abilities.TriggeredAbility chooseTriggeredAbility(List<mage.abilities.TriggeredAbility> abilities, Game game) {
        if (abilities.size() <= 1) return abilities.isEmpty() ? null : abilities.get(0);
        List<String[]> o = new ArrayList<>();
        for (mage.abilities.TriggeredAbility t : abilities) {
            MageObject so = game.getObject(t.getSourceId());
            o.add(new String[]{t.getId().toString(), (so == null ? "" : so.getName() + ": ") + J.strip(t.getRule())});
        }
        List<Integer> r = ask(game, "order", "Several abilities triggered. Pick which goes on the stack next (the last one put on the stack resolves first).", o, 1, 1);
        return abilities.get(r.isEmpty() || r.get(0) < 0 || r.get(0) >= abilities.size() ? 0 : r.get(0));
    }

    @Override
    public int chooseReplacementEffect(Map<String, String> effectsMap, Map<String, MageObject> objectsMap, Game game) {
        if (effectsMap.size() <= 1) return 0;
        List<String[]> o = new ArrayList<>();
        for (Map.Entry<String, String> e : effectsMap.entrySet()) o.add(new String[]{e.getKey(), J.strip(e.getValue())});
        List<Integer> r = ask(game, "replacement", "Several replacement effects apply. Choose which applies first (rule 616.1).", o, 1, 1);
        return r.isEmpty() || r.get(0) < 0 || r.get(0) >= o.size() ? 0 : r.get(0);
    }
}
