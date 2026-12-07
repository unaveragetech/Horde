package horde;

import mage.MageObject;
import mage.abilities.Ability;
import mage.abilities.effects.ContinuousEffect;
import mage.cards.Card;
import mage.constants.CommanderCardType;
import mage.constants.Zone;
import mage.game.Game;
import mage.game.permanent.Permanent;
import mage.game.stack.StackObject;
import mage.players.Player;

import java.util.*;

/** Builds the JSON picture of the table for one viewer. Opponents' hands/libraries are only counts. */
public final class Snapshot {
    private static final java.util.Map<UUID, String> NAMES = new java.util.concurrent.ConcurrentHashMap<>();

    static String cols(MageObject o, Game g) {
        try {
            mage.ObjectColor c = o.getColor(g);
            return (c.isWhite() ? "W" : "") + (c.isBlue() ? "U" : "") + (c.isBlack() ? "B" : "") + (c.isRed() ? "R" : "") + (c.isGreen() ? "G" : "");
        } catch (Exception e) { return ""; }
    }

    static String card(Game g, MageObject o) {
        if (o == null) return "null";
        StringBuilder b = new StringBuilder("{\"id\":" + J.q(o.getId().toString()) + ",\"name\":" + J.q(o.getName()));
        b.append(",\"cost\":").append(J.q(o.getManaCost() == null ? "" : o.getManaCost().getText()));
        b.append(",\"mv\":").append(o.getManaValue()).append(",\"col\":").append(J.q(cols(o, g)));
        b.append(",\"types\":").append(J.q(o.getCardType(g).toString().replaceAll("[\\[\\]]", "")));
        b.append(",\"sub\":").append(J.q(o.getSubtype(g).toString().replaceAll("[\\[\\]]", "")));
        if (o.isCreature(g)) b.append(",\"pt\":").append(J.q(o.getPower().getValue() + "/" + o.getToughness().getValue()));
        StringBuilder rules = new StringBuilder();
        try { for (String r : (o instanceof mage.cards.Card ? ((mage.cards.Card) o).getRules(g) : o instanceof mage.game.permanent.Permanent ? ((mage.game.permanent.Permanent) o).getRules(g) : new ArrayList<String>())) rules.append(J.strip(r)).append(" "); } catch (Exception e) { }
        b.append(",\"text\":").append(J.q(rules.toString().trim()));
        if (o instanceof Card) b.append(",\"owner\":").append(J.q(String.valueOf(((Card) o).getOwnerId())));
        return b.append('}').toString();
    }

    static String perm(Game g, Permanent p) {
        StringBuilder b = new StringBuilder("{\"id\":" + J.q(p.getId().toString()) + ",\"name\":" + J.q(p.getName()));
        b.append(",\"ctrl\":").append(J.q(p.getControllerId().toString())).append(",\"col\":").append(J.q(cols(p, g)));
        b.append(",\"types\":").append(J.q(p.getCardType(g).toString().replaceAll("[\\[\\]]", "")));
        b.append(",\"sub\":").append(J.q(p.getSubtype(g).toString().replaceAll("[\\[\\]]", "")));
        b.append(",\"tapped\":").append(p.isTapped()).append(",\"sick\":").append(p.isCreature(g) && p.hasSummoningSickness());
        b.append(",\"attacking\":").append(p.isAttacking()).append(",\"token\":").append(p.isToken());
        b.append(",\"damage\":").append(p.getDamage());
        if (p.isCreature(g)) {
            b.append(",\"pt\":").append(J.q(p.getPower().getValue() + "/" + p.getToughness().getValue()));
            Card base = g.getCard(p.getId());
            if (base != null && !p.isToken())
                b.append(",\"basept\":").append(J.q(base.getPower().getValue() + "/" + base.getToughness().getValue()));
        }
        StringBuilder cs = new StringBuilder();
        p.getCounters(g).forEach((k, v) -> cs.append(k).append(' ').append(v.getCount()).append(", "));
        b.append(",\"counters\":").append(J.q(cs.toString()));
        StringBuilder kw = new StringBuilder();
        try { p.getAbilities(g).forEach(a -> { if (a.getRule() != null && a.getRule().length() < 24 && !a.isManaAbility()) kw.append(J.strip(a.getRule())).append(", "); }); } catch (Exception e) { }
        b.append(",\"kw\":").append(J.q(kw.toString()));
        return b.append('}').toString();
    }

    /** Mana pool, player counters (poison, energy...), and commander damage taken, keyed by commander name. */
    static String extra(Game g, Player p) {
        StringBuilder b = new StringBuilder("{");
        try {
            mage.players.ManaPool mp = p.getManaPool();
            b.append("\"mana\":{\"W\":").append(mp.getWhite()).append(",\"U\":").append(mp.getBlue()).append(",\"B\":").append(mp.getBlack())
                    .append(",\"R\":").append(mp.getRed()).append(",\"G\":").append(mp.getGreen()).append(",\"C\":").append(mp.getColorless()).append("}");
        } catch (Exception e) { b.append("\"mana\":{}"); }
        StringBuilder cs = new StringBuilder();
        try { p.getCountersAsCopy().forEach((k, v) -> cs.append(k).append(' ').append(v.getCount()).append(", ")); } catch (Exception e) { }
        b.append(",\"counters\":").append(J.q(cs.toString()));
        b.append(",\"lands\":").append(p.getLandsPlayed()).append(",\"landMax\":").append(p.getLandsPerTurn());
        StringBuilder cn = new StringBuilder("["), ident = new StringBuilder();
        try {
            boolean cf = true;
            for (UUID cid : ((mage.game.GameCommanderImpl) g).getCommandersIds(p, CommanderCardType.COMMANDER_OR_OATHBREAKER, false)) {
                Card c = g.getCard(cid);
                if (c != null) NAMES.put(cid, c.getName());   // the card is gone once its owner leaves
                if (c == null) continue;
                cn.append(cf ? "" : ",").append(J.q(c.getName())); cf = false;
                mage.filter.FilterMana fm = c.getColorIdentity();
                for (String[] x : new String[][]{{"W", "w"}, {"U", "u"}, {"B", "b"}, {"R", "r"}, {"G", "g"}}) {
                    boolean has = x[1].equals("w") ? fm.isWhite() : x[1].equals("u") ? fm.isBlue() : x[1].equals("b") ? fm.isBlack() : x[1].equals("r") ? fm.isRed() : fm.isGreen();
                    if (has && ident.indexOf(x[0]) < 0) ident.append(x[0]);
                }
            }
        } catch (Exception e) { }
        int tax = 0;
        StringBuilder taxes = new StringBuilder();
        try {
            mage.watchers.common.CommanderPlaysCountWatcher pw = g.getState().getWatcher(mage.watchers.common.CommanderPlaysCountWatcher.class);
            if (pw != null) for (UUID cid : ((mage.game.GameCommanderImpl) g).getCommandersIds(p, CommanderCardType.COMMANDER_OR_OATHBREAKER, false)) {
                int one = 2 * pw.getPlaysCount(cid);
                tax = Math.max(tax, one);
                mage.cards.Card cc = g.getCard(cid);
                if (cc != null) taxes.append(taxes.length() > 0 ? "," : "").append(J.q(cc.getName())).append(':').append(one);
            }
        } catch (Exception e) { }
        b.append(",\"tax\":").append(tax);
        b.append(",\"taxes\":{").append(taxes).append('}');
        b.append(",\"cmdrs\":").append(cn).append("],\"ident\":").append(J.q(ident.toString()));
        b.append(",\"cmdrDmg\":{");
        boolean f = true;
        try {
            for (UUID pid : g.getPlayerList()) {
                Player q = g.getPlayer(pid);
                if (q == null) continue;
                for (UUID cid : ((mage.game.GameCommanderImpl) g).getCommandersIds(q, CommanderCardType.COMMANDER_OR_OATHBREAKER, false)) {
                    mage.watchers.common.CommanderInfoWatcher w = g.getState().getWatcher(mage.watchers.common.CommanderInfoWatcher.class, cid);
                    Integer d = w == null ? null : w.getDamageToPlayer().get(p.getId());
                    if (d != null && d > 0) {
                        Card c = g.getCard(cid);
                        b.append(f ? "" : ",").append(J.q(c != null ? c.getName() : NAMES.getOrDefault(cid, "A departed commander"))).append(':').append(d); f = false;
                    }
                }
            }
        } catch (Exception e) { }
        return b.append("}}").toString();
    }

    public static String build(Game g, UUID viewer) {
        StringBuilder b = new StringBuilder("{\"t\":\"state\"");
        b.append(",\"turn\":").append(g.getTurnNum());
        b.append(",\"phase\":").append(J.q(g.getTurnPhaseType() == null ? "" : g.getTurnPhaseType().toString()));
        b.append(",\"step\":").append(J.q(g.getTurnStepType() == null ? "" : g.getTurnStepType().name()));
        b.append(",\"active\":").append(J.q(String.valueOf(g.getActivePlayerId())));
        b.append(",\"priority\":").append(J.q(String.valueOf(g.getPriorityPlayerId())));
        b.append(",\"viewer\":").append(J.q(viewer.toString()));
        b.append(",\"monarch\":").append(J.q(String.valueOf(g.getMonarchId())));
        b.append(",\"initiative\":").append(J.q(String.valueOf(g.getInitiativeId())));
        // turn order: starting from the active player, clockwise
        b.append(",\"order\":[");
        boolean first = true;
        for (UUID id : g.getPlayerList()) { b.append(first ? "" : ",").append(J.q(id.toString())); first = false; }
        b.append("],\"players\":[");
        first = true;
        for (UUID id : g.getPlayerList()) {
            Player p = g.getPlayer(id);
            if (p == null) continue;
            b.append(first ? "" : ","); first = false;
            b.append("{\"id\":").append(J.q(id.toString())).append(",\"name\":").append(J.q(p.getName()));
            b.append(",\"life\":").append(p.getLife()).append(",\"lost\":").append(p.hasLost());
            b.append(",\"library\":").append(p.getLibrary().size()).append(",\"handN\":").append(p.getHand().size());
            boolean me = id.equals(viewer);
            b.append(",\"hand\":[");
            if (me) { boolean f = true; for (Card c : p.getHand().getCards(g)) { b.append(f ? "" : ",").append(card(g, c)); f = false; } }
            b.append("],\"graveyard\":[");
            { boolean f = true; for (Card c : p.getGraveyard().getCards(g)) { b.append(f ? "" : ",").append(card(g, c)); f = false; } }
            b.append("],\"command\":[");
            { boolean f = true; for (Card c : g.getCommanderCardsFromCommandZone(p, CommanderCardType.COMMANDER_OR_OATHBREAKER)) { b.append(f ? "" : ",").append(card(g, c)); f = false; } }
            b.append("],\"extra\":").append(extra(g, p));
            b.append("}");
        }
        b.append("],\"battlefield\":[");
        first = true;
        for (Permanent p : g.getBattlefield().getAllActivePermanents()) { b.append(first ? "" : ",").append(perm(g, p)); first = false; }
        b.append("],\"exile\":[");
        first = true;
        try { for (Card c : g.getExile().getAllCards(g)) { b.append(first ? "" : ",").append(card(g, c)); first = false; } } catch (Exception e) { }
        // stack: XMage's stack iterates top-first
        b.append("],\"stack\":[");
        first = true;
        for (StackObject so : g.getStack()) {
            b.append(first ? "" : ","); first = false;
            Ability ab = so.getStackAbility();
            String nm = so.getName();
            if (!(so instanceof mage.game.stack.Spell) && ab != null) { MageObject srcObj = g.getObject(ab.getSourceId()); if (srcObj != null) nm = srcObj.getName(); }
            b.append("{\"id\":").append(J.q(so.getId().toString())).append(",\"name\":").append(J.q(nm));
            b.append(",\"ctrl\":").append(J.q(String.valueOf(so.getControllerId())));
            b.append(",\"kind\":").append(J.q(so instanceof mage.game.stack.Spell ? "spell" : "ability"));
            b.append(",\"text\":").append(J.q(ab == null ? "" : J.strip(ab.getRule())));
            b.append(",\"targets\":[");
            boolean f = true;
            if (ab != null) for (mage.target.Target t : ab.getTargets()) for (UUID tid : t.getTargets()) {
                MageObject o = g.getObject(tid);
                Player tp = g.getPlayer(tid);
                b.append(f ? "" : ",").append(J.q(tp != null ? tp.getName() : o != null ? o.getName() : tid.toString())); f = false;
            }
            b.append("]}");
        }
        // continuous effects in layer order (rule 613): what is shaping the board right now
        b.append("],\"layers\":[");
        first = true;
        try {
            for (ContinuousEffect e : g.getContinuousEffects().getLayeredEffects(g)) {
                Set<Ability> abs = g.getContinuousEffects().getLayeredEffectAbilities(e);
                Ability src = abs == null || abs.isEmpty() ? null : abs.iterator().next();
                MageObject so = src == null ? null : g.getObject(src.getSourceId());
                if (src != null) { Zone z = g.getState().getZone(src.getSourceId()); if (z == Zone.HAND || z == Zone.LIBRARY || z == Zone.GRAVEYARD) continue; }
                String txt = "";
                try { txt = src == null ? "" : J.strip(e.getText(src.getModes().getMode())); } catch (Exception ex) { }
                b.append(first ? "" : ",").append("{\"layer\":").append(J.q(e.getLayer() == null ? "" : e.getLayer().name()))
                        .append(",\"sub\":").append(J.q(e.getSublayer() == null ? "" : e.getSublayer().name()))
                        .append(",\"src\":").append(J.q(so == null ? "?" : so.getName()))
                        .append(",\"text\":").append(J.q(txt)).append("}");
                first = false;
            }
        } catch (Exception e) { }
        b.append("],\"combat\":[");
        first = true;
        try {
            for (mage.game.combat.CombatGroup cg : g.getCombat().getGroups()) {
                b.append(first ? "" : ",").append("{\"attackers\":[");
                boolean f = true;
                for (UUID a : cg.getAttackers()) { b.append(f ? "" : ",").append(J.q(a.toString())); f = false; }
                b.append("],\"blockers\":[");
                f = true;
                for (UUID a : cg.getBlockers()) { b.append(f ? "" : ",").append(J.q(a.toString())); f = false; }
                b.append("],\"defender\":").append(J.q(String.valueOf(cg.getDefenderId()))).append("}");
                first = false;
            }
        } catch (Exception e) { }
        return b.append("]}").toString();
    }
}
