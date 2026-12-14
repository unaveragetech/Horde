package io.github.unaveragetech.horde

import java.net.HttpURLConnection
import java.net.URL

/** Card images and public deck lists are fetched with Android's own HTTPS stack (Python's failed against the image server). */
object Net {
    @JvmStatic
    fun get(url: String, userAgent: String, accept: String): ByteArray? {
        val c = URL(url).openConnection() as HttpURLConnection
        return try {
            c.connectTimeout = 15000
            c.readTimeout = 15000
            c.setRequestProperty("User-Agent", userAgent)
            c.setRequestProperty("Accept", accept)
            if (c.responseCode == 404) null else c.inputStream.use { it.readBytes() }
        } finally {
            c.disconnect()
        }
    }
}
