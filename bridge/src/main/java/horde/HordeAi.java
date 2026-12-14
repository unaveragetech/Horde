package horde;

import mage.MageObject;
import mage.abilities.Ability;
import mage.abilities.ActivatedAbility;
import mage.abilities.costs.Cost;
import mage.cards.Card;
import mage.constants.CommanderCardType;
import mage.constants.PhaseStep;
import mage.game.permanent.Permanent;
import mage.constants.RangeOfInfluence;
import mage.game.Game;
import mage.player.ai.ComputerPlayer7;

import java.util.*;

/**
 * XMage's AI, guarded against a recursion: when it controls blocking ("you choose which creatures
 * block", e.g. Brutal Hordechief), declaring blocks re-triggers that same effect until the stack
 * overflows and the game process dies. The nested request is ignored, so that combat gets no blocks.
 */
public class HordeAi extends ComputerPlayer7 {
    private boolean blocking;

    public HordeAi(String name, RangeOfInfluence range, int skill) {
        super(name, range, skill);
    }

    private HordeAi(final HordeAi player) {
        super(player);
    }

    /** Much less look-ahead, for playing many games: weaker moves, but the same for every list compared. */
    void quick() {
        maxThinkTimeSecs = 1;
        maxNodes = 250;
        maxDepth = 3;
    }

    @Override
    public HordeAi copy() {
        return new HordeAi(this);
    }

    @Override
    public void selectBlockers(Ability source, Game game, UUID defendingPlayerId) {
        if (blocking) return;
        blocking = true;
        try {
            super.selectBlockers(source, game, defendingPlayerId);
        } finally {
            blocking = false;
        }
    }

    // ---- moves the search never makes ----------------------------------------------------------
    // The search scores a board by life, permanents and cards. A move whose payoff comes later (Rex,
    // Cyber-Hound putting a brain counter on a card to borrow its abilities) scores nothing, so it is never
    // taken. These two rules cover commanders built that way.

    private final Set<String> used = new HashSet<>();

    private List<Permanent> commandersInPlay(Game game) {
        List<Permanent> out = new ArrayList<>();
        try {
            for (UUID id : ((mage.game.GameCommanderImpl) game).getCommandersIds(this, CommanderCardType.COMMANDER_OR_OATHBREAKER, false)) {
                Permanent p = game.getPermanent(id);
                if (p != null && playerId.equals(p.getControllerId())) out.add(p);
            }
        } catch (Exception e) { }
        return out;
    }

    private static String rules(Game game, Permanent p) {
        try { return String.join(" ", p.getRules(game)).toLowerCase(); } catch (Exception e) { return ""; }
    }

    @Override
    public boolean priority(Game game) {
        try {
            if (useCommander(game)) return true;
        } catch (Exception e) { System.err.println("commander move skipped: " + e); }
        return super.priority(game);
    }

    /** After combat, once a turn each: use the commander's own abilities that cost only mana, energy or tapping. */
    private boolean useCommander(Game game) {
        if (!game.isActivePlayer(playerId) || !game.getStack().isEmpty() || game.getTurnStepType() != PhaseStep.POSTCOMBAT_MAIN) return false;
        List<Permanent> mine = commandersInPlay(game);
        if (mine.isEmpty()) return false;
        for (ActivatedAbility a : getPlayable(game, true)) {
            if (a.isManaAbility()) continue;
            Permanent source = null;
            for (Permanent p : mine) if (p.getId().equals(a.getSourceId())) source = p;
            if (source == null) continue;
            String rule = a.getRule().toLowerCase();
            if (rule.contains("sacrifice") || rule.contains("discard") || rule.contains("pay life") || rule.startsWith("equip")) continue;
            boolean safe = true;
            for (Cost c : a.getCosts()) {
                String kind = c.getClass().getSimpleName();
                if (!kind.equals("PayEnergyCost") && !kind.equals("TapSourceCost")) safe = false;
            }
            if (!safe || !used.add(game.getTurnNum() + " " + rule)) continue;
            ActivatedAbility move = (ActivatedAbility) a.copy();
            if (rules(game, source).contains("activated abilities of all cards in exile") && !move.getTargets().isEmpty()) {
                Card pick = bestToBorrow(game);
                if (pick == null) continue;
                move.getTargets().get(0).add(pick.getId(), game);
            }
            if (activateAbility(move, game)) return true;
        }
        return false;
    }

    /** The graveyard creature whose abilities are most worth having. */
    private Card bestToBorrow(Game game) {
        Card best = null;
        int score = 0;
        for (mage.players.Player p : game.getPlayers().values())
            for (Card c : p.getGraveyard().getCards(game)) {
                if (!c.isCreature(game)) continue;
                int abilities = 0;
                for (Ability a : c.getAbilities(game)) if (a.isActivatedAbility()) abilities++;
                int s = abilities * 100 + (abilities > 0 ? c.getManaValue() : 0);
                if (s > score) { score = s; best = c; }
            }
        return best;
    }

    /** A commander that is paid for connecting attacks whoever cannot block it profitably. */
    @Override
    public void selectAttackers(Game game, UUID attackingPlayerId) {
        super.selectAttackers(game, attackingPlayerId);
        try {
            for (Permanent c : commandersInPlay(game)) {
                if (c.isAttacking() || !rules(game, c).contains("deals combat damage to a player")) continue;
                for (UUID opponent : game.getOpponents(playerId)) {
                    mage.players.Player o = game.getPlayer(opponent);
                    if (o == null || !o.isInGame() || !c.canAttack(opponent, game)) continue;
                    boolean risky = false;
                    for (Permanent b : game.getBattlefield().getAllActivePermanents(opponent))
                        if (b.isCreature(game) && !b.isTapped() && b.canBlock(c.getId(), game) && b.getPower().getValue() >= c.getToughness().getValue()) risky = true;
                    if (!risky) { declareAttacker(c.getId(), opponent, game, false); break; }
                }
            }
        } catch (Exception e) { System.err.println("commander attack skipped: " + e); }
    }
}
