package io.github.unaveragetech.horde

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.util.UUID
import kotlin.concurrent.thread

/** The whole app is the desktop web UI, served from this phone to this WebView. */
class MainActivity : Activity() {
    private lateinit var web: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        EngineHost.init(this)
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            setBackgroundColor(Color.rgb(16, 19, 26))
            webChromeClient = WebChromeClient()
            addJavascriptInterface(Native(), "HordeNative")
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (request.url.host == "127.0.0.1") return false
                    if (request.url.scheme == "https") startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(request.url.toString())))
                    return true
                }
            }
        }
        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.rgb(16, 19, 26))
            addView(web)
        }
        // keep the page clear of the status bar, notch, navigation bar and keyboard
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val i = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(i.left, i.top, i.right, i.bottom)
            WindowInsetsCompat.CONSUMED
        }
        setContentView(root)
        // the loading screen is a page inside the APK, so it shows (and checks for updates) while the server starts
        web.loadUrl("file:///android_asset/web/splash.html")
        thread { open() }
    }

    private val updater by lazy {
        Updater(this) { json -> runOnUiThread { web.evaluateJavascript("window.updProgress && window.updProgress($json)", null) } }
    }

    /** What the page may ask of Android: the start-up progress and the in-app update (the WebView only ever shows our own pages). */
    inner class Native {
        @JavascriptInterface fun serverUrl(): String = Server.url ?: ""
        // loaded by the app, not the page: the server's cookie is refused when a file page navigates to it
        @JavascriptInterface fun openTable() { runOnUiThread { Server.url?.let { web.loadUrl(it) } } }
        @JavascriptInterface fun startStage(): String = Server.stage
        @JavascriptInterface fun startError(): String = Server.error
        @JavascriptInterface fun updateState(): String = updater.status()
        @JavascriptInterface fun skip(version: String) { Server.skipped = version }   // "Later" lasts until the app restarts
        @JavascriptInterface fun skipped(): String = Server.skipped
        @JavascriptInterface fun meteredNetwork(): Boolean = updater.metered()
        @JavascriptInterface fun downloadUpdate(url: String, sha256: String, size: Double, version: String): Boolean =
            updater.download(url, sha256, size.toLong(), version)
        @JavascriptInterface fun installUpdate(): String = try { updater.install() } catch (e: Exception) { "error" }
        @JavascriptInterface fun info(): String {
            val pi = packageManager.getPackageInfo(packageName, 0)
            updater.cleanup(pi.versionName ?: "")
            return org.json.JSONObject().put("versionName", pi.versionName ?: "").put("versionCode", pi.longVersionCode).toString()
        }
    }

    private fun open() {
        try {
            Server.error = ""
            synchronized(Server) { if (Server.url == null) Server.url = start() }
        } catch (e: Throwable) {
            android.util.Log.e("Horde", "start failed", e)
            Server.error = e.toString()
        }
    }

    private fun start(): String {
        val bridge = File(filesDir, "bridge")
        unpack(bridge)
        Server.stage = "python"
        if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
        val token = UUID.randomUUID().toString().replace("-", "")
        Server.stage = "server"
        val port = Python.getInstance().getModule("horde_android").callAttr("start", bridge.absolutePath, token, 47823).toInt()
        if (BuildConfig.DEBUG) android.util.Log.i("Horde", "server $port $token")   // for scripted testing of debug builds
        return "http://127.0.0.1:$port/?k=$token"
    }

    /** Copy decks and the card database out of the APK after an install or update. Your decks are kept. */
    private fun unpack(bridge: File) {
        val stamp = File(bridge, "version")
        val version = "${BuildConfig.VERSION_CODE}:${packageManager.getPackageInfo(packageName, 0).lastUpdateTime}"
        if (stamp.exists() && stamp.readText() == version) return
        Server.stage = "unpack"
        File(bridge, "db").deleteRecursively()
        fun copy(path: String) {
            val children = assets.list(path) ?: emptyArray()
            val target = File(filesDir, path)
            if (children.isEmpty()) {
                target.parentFile?.mkdirs()
                assets.open(path).use { input -> target.outputStream().use { input.copyTo(it) } }
            } else children.forEach { copy("$path/$it") }
        }
        copy("bridge")
        stamp.writeText(version)
    }

    // no music or effects while the app is in the background
    override fun onPause() { super.onPause(); web.onPause() }
    override fun onResume() { super.onResume(); web.onResume() }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        // Back closes whatever window is open on the page; with nothing open it leaves the game running
        web.evaluateJavascript("window.hordeBack ? window.hordeBack() : false") { handled ->
            if (handled != "true") moveTaskToBack(true)
        }
    }
}

object Server {
    @Volatile var url: String? = null
    @Volatile var stage = ""
    @Volatile var error = ""
    @Volatile var skipped = ""
}
