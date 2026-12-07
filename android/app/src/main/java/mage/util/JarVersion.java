package mage.util;

/** Replaces XMage's: dex classes have no jar URL. "From classes" keeps the shipped card database. */
public class JarVersion {
    public static final String JAR_BUILD_TIME_FROM_CLASSES = "runtime";
    public static String getBuildTime(Class clazz) { return JAR_BUILD_TIME_FROM_CLASSES; }
    public static boolean isBuildTimeOk(String buildTime) { return false; }
}
