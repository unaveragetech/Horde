package horde.awt.geom;

public abstract class Rectangle2D implements java.io.Serializable {
    public static class Double extends Rectangle2D {
        public double x, y, width, height;
        public Double(double x, double y, double width, double height) {
            this.x = x; this.y = y; this.width = width; this.height = height;
        }
    }
}
