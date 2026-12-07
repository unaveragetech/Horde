package io.github.unaveragetech.horde

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.IBinder
import android.os.Process

/** Starts and ends engine processes for the Python server (called through Chaquopy). */
object EngineHost {
    private lateinit var app: Context
    private val connections = HashMap<Int, ServiceConnection>()
    private var next = 0

    fun init(context: Context) { app = context.applicationContext }

    private fun intent(slot: Int) =
        Intent(app, if (slot == 0) EngineService.Slot1::class.java else EngineService.Slot2::class.java)

    @JvmStatic
    @Synchronized
    fun start(port: Int, secret: String, args: Array<String>): Int {
        val slot = next
        next = 1 - next
        val connection = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName?, service: IBinder?) {}
            override fun onServiceDisconnected(name: ComponentName?) {}
        }
        val start = intent(slot).putExtra("port", port).putExtra("secret", secret).putExtra("args", args)
        // bound as well as started: the engine keeps the app's priority while it thinks
        app.bindService(start, connection, Context.BIND_AUTO_CREATE or Context.BIND_IMPORTANT)
        app.startService(start)
        connections[slot] = connection
        return slot
    }

    @JvmStatic
    @Synchronized
    fun stop(slot: Int, pid: Int) {
        connections.remove(slot)?.let { app.unbindService(it) }
        app.stopService(intent(slot))
        if (pid > 0 && pid != Process.myPid()) Process.killProcess(pid)
    }
}
