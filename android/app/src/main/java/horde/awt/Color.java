package horde.awt;

/** The little of java.awt.Color that XMage cards use. */
public class Color implements java.io.Serializable {
    public static final Color RED = new Color(255, 0, 0), red = RED;
    public static final Color GREEN = new Color(0, 255, 0), green = GREEN;
    private final int r, g, b;
    public Color(int r, int g, int b) { this.r = r; this.g = g; this.b = b; }
    public int getRed() { return r; }
    public int getGreen() { return g; }
    public int getBlue() { return b; }
}
