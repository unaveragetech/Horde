package horde;

import java.io.*;
import java.nio.charset.StandardCharsets;

/** Line-oriented JSON channel: stdout out, stdin in. */
public final class Io {
    private static PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), false, StandardCharsets.UTF_8);
    private static BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));

    /** Use another channel than stdin/stdout (the Android app talks over a local socket). */
    public static void use(InputStream input, OutputStream output) throws IOException {
        in = new BufferedReader(new InputStreamReader(input, "UTF-8"));
        out = new PrintStream(output, false, "UTF-8");
    }

    public static synchronized void send(String json) { out.println(json); out.flush(); }

    public static String read() {
        try { return in.readLine(); } catch (IOException e) { return null; }
    }
}
