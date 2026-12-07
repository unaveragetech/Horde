package horde;

import mage.abilities.Ability;
import mage.constants.RangeOfInfluence;
import mage.game.Game;
import mage.player.ai.ComputerPlayer7;

import java.util.UUID;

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
}
