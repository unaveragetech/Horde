package io.github.unaveragetech.horde;

import android.app.Service;
import android.content.Intent;
import android.os.Binder;
import android.os.IBinder;
import android.os.Process;
import android.util.Log;

import java.io.File;
import java.io.OutputStream;
import java.net.Socket;

/**
 * One XMage game in its own process (XMage keeps static state and exits when a game ends).
 * It connects back to the app's Python server and speaks the same JSON lines as on the desktop.
 */
public class EngineService extends Service {
    public static class Slot1 extends EngineService { }
    public static class Slot2 extends EngineService { }

    private boolean running;

    @Override public IBinder onBind(Intent intent) { return new Binder(); }

    @Override
    public synchronized int onStartCommand(Intent intent, int flags, int startId) {
        if (running || intent == null) return START_NOT_STICKY;
        running = true;
        final int port = intent.getIntExtra("port", 0);
        final String secret = intent.getStringExtra("secret");
        final String[] args = intent.getStringArrayExtra("args");
        final File home = new File(getFilesDir(), "bridge");
        // XMage only lets threads named "GAME..." change a game; a big stack matches the desktop main thread
        new Thread(null, () -> play(port, secret, args, home), "GAME horde", 16L << 20).start();
        return START_NOT_STICKY;
    }

    private static void play(int port, String secret, String[] args, File home) {
        try (Socket socket = new Socket("127.0.0.1", port)) {
            OutputStream out = socket.getOutputStream();
            out.write((secret + " " + Process.myPid() + "\n").getBytes("UTF-8"));
            out.flush();
            System.setProperty("user.home", home.getAbsolutePath());   // card database: ~/db
            horde.Io.use(socket.getInputStream(), out);
            try {
                horde.HordeBridge.main(args);                            // exits the process when the game ends
            } catch (Throwable e) {
                Log.e("HordeEngine", "game failed", e);
                horde.Io.send("Exception in engine: " + e);
            }
        } catch (Throwable e) {
            Log.e("HordeEngine", "engine could not start", e);
        }
        Process.killProcess(Process.myPid());
    }
}
