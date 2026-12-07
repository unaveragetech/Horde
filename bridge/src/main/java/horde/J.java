package horde;

import java.util.*;

/** Minimal JSON writer/reader (no external deps). */
public final class J {
    public static String q(String s) {
        if (s == null) return "null";
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            switch (c) {
                case '"': b.append("\\\""); break;
                case '\\': b.append("\\\\"); break;
                case '\n': b.append("\\n"); break;
                case '\r': break;
                case '\t': b.append(' '); break;
                default: if (c < 32) b.append(' '); else b.append(c);
            }
        }
        return b.append('"').toString();
    }

    public static String strip(String html) {
        if (html == null) return "";
        return html.replaceAll("<[^>]*>", "").replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">");
    }

    /** Extract an int array "choice":[..] from an answer line. */
    public static List<Integer> ints(String line, String key) {
        List<Integer> out = new ArrayList<>();
        int i = line.indexOf("\"" + key + "\"");
        if (i < 0) return out;
        int a = line.indexOf('[', i), b = line.indexOf(']', a);
        if (a < 0 || b < 0) return out;
        for (String p : line.substring(a + 1, b).split(",")) {
            p = p.trim();
            if (!p.isEmpty()) try { out.add(Integer.parseInt(p)); } catch (NumberFormatException e) { }
        }
        return out;
    }
}
