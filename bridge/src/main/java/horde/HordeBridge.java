package horde;

import mage.cards.decks.Deck;
import mage.cards.decks.DeckCardLists;
import mage.cards.decks.importer.DeckImporter;
import mage.cards.repository.CardScanner;
import mage.constants.MultiplayerAttackOption;
import mage.constants.RangeOfInfluence;
import mage.game.CommanderFreeForAll;
import mage.game.Game;
import mage.game.mulligan.MulliganType;
import mage.players.Player;

import java.util.*;

/**
 * args: [--human NAME] deck1.txt deck2.txt deck3.txt deck4.txt
 * With --human the first deck is the human's seat (relayed over stdin/stdout); the rest are XMage AIs.
 */
public class HordeBridge {
    static final List<String> pendingLog = new ArrayList<>();
    static String lastState = "";
    static UUID viewer;

    static synchronized String stateLine(Game g, UUID v) {
        String s = Snapshot.build(g, v);
        StringBuilder log = new StringBuilder(",\"log\":[");
        for (int i = 0; i < pendingLog.size(); i++) log.append(i == 0 ? "" : ",").append(J.q(pendingLog.get(i)));
        pendingLog.clear();
        return s.substring(0, s.length() - 1) + log + "]}";
    }

    public static void main(String[] a) throws Exception {
        String human = null;
        int life = 40, first = 0, turnCap = 0;
        boolean quick = false;
        int[] skills = new int[0];
        List<String> decks = new ArrayList<>();
        for (int i = 0; i < a.length; i++) {
            if (a[i].equals("--human")) human = a[++i];
            else if (a[i].equals("--quick")) quick = true;          // simulation: shallow AI, stops once seat 0 is out
            else if (a[i].equals("--turns")) turnCap = Integer.parseInt(a[++i]);
            else if (a[i].equals("--first")) first = Integer.parseInt(a[++i]);
            else if (a[i].equals("--life")) life = Integer.parseInt(a[++i]);
            else if (a[i].equals("--skills")) { String[] sp = a[++i].split(","); skills = new int[sp.length]; for (int k = 0; k < sp.length; k++) skills[k] = Integer.parseInt(sp[k].trim()); }
            else decks.add(a[i]);
        }
        CardScanner.scan();
        Game game = new CommanderFreeForAll(MultiplayerAttackOption.MULTIPLE, RangeOfInfluence.ALL,
                MulliganType.GAME_DEFAULT.getMulligan(1), life, 7);
        mage.game.match.Match match = new mage.game.CommanderFreeForAllMatch(new mage.game.match.MatchOptions("horde", "Commander Free For All", true));
        Map<String, mage.cards.repository.CardInfo> cache = new HashMap<>();
        List<Player> ps = new ArrayList<>();
        for (int i = 0; i < decks.size(); i++) {
            Player p;
            int sk = i < skills.length ? Math.max(1, Math.min(10, skills[i])) : 3;
            if (i == 0 && human != null) p = new BridgePlayer(human, RangeOfInfluence.ALL, 3);
            else p = new HordeAi("AI" + (i + (human == null ? 1 : 0)), RangeOfInfluence.ALL, sk);
            if (quick && p instanceof HordeAi) ((HordeAi) p).quick();
            DeckCardLists l = DeckImporter.importDeckFromFile(decks.get(i), true);
            Deck d = Deck.load(l, false, false, cache);
            game.loadCards(d.getCards(), p.getId());
            game.loadCards(d.getSideboard(), p.getId());
            game.addPlayer(p, d);
            match.addPlayer(p, d);
            ps.add(p);
        }
        viewer = ps.get(0).getId();
        final boolean fast = quick;
        final int cap = turnCap;
        game.addTableEventListener(ev -> {
            String m = J.strip(String.valueOf(ev.getMessage()));
            String t = String.valueOf(ev.getEventType());
            if (t.equals("INFO") || t.equals("STATUS")) synchronized (HordeBridge.class) { pendingLog.add(m); }
            if (t.equals("INFO") || t.equals("STATUS") || t.equals("UPDATE")) {
                String s = stateLine(game, viewer);
                String key = s.replaceAll("\"log\":.*", "");
                if (!key.equals(lastState) || !s.endsWith("\"log\":[]}")) { lastState = key; Io.send(s); }
                // a simulation only asks how seat 0 did: once that is settled, the rest is wasted time
                if (fast && (ps.get(0).hasLost() || (cap > 0 && game.getTurnNum() > cap))) {
                    Io.send("{\"t\":\"end\",\"turn\":" + game.getTurnNum() + ",\"winner\":\"\",\"cut\":true}");
                    System.exit(0);
                }
            }
        });
        game.setGameOptions(new mage.game.GameOptions());
        game.start(ps.get(Math.floorMod(first, ps.size())).getId());
        StringBuilder end = new StringBuilder("{\"t\":\"end\",\"turn\":" + game.getTurnNum() + ",\"winner\":" + J.q(String.valueOf(game.getWinner())) + "}");
        Io.send(stateLine(game, viewer));
        Io.send(end.toString());
        System.exit(0);
    }
}
