package com.eddyizm.tempus.helper

import android.net.Uri
import android.util.Log
import com.eddyizm.tempus.App
import com.eddyizm.tempus.subsonic.models.Child
import com.google.gson.reflect.TypeToken
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/**
 * Songs you do not have yet (Deezer results from Undertow), played at once from YouTube Music while Undertow
 * downloads them into the library. Ids are "dz:<deezer id>"; the player gets dzyt://<deezer id> and the real
 * stream is looked up only when the track opens. The list is kept on disk so a restored queue still plays.
 */
object DriftPreview {
    private const val TAG = "DriftPreview"
    const val PREFIX = "dz:"
    const val SCHEME = "dzyt"
    private const val KEEP = 300

    data class P(val deezerId: Long, val title: String, val artist: String, val album: String, val duration: Int,
                 val cover: String?, @Volatile var videoId: String? = null, @Volatile var at: Long = 0)

    private val file = JsonFile<List<P>>({ File(App.getContext().filesDir, "drift_preview.json") }, object : TypeToken<List<P>>() {}.type)
    private val map: ConcurrentHashMap<Long, P> by lazy {
        ConcurrentHashMap<Long, P>().also { m -> file.read()?.forEach { p -> if (p != null) m[p.deezerId] = p } }
    }
    private val io = Executors.newSingleThreadExecutor()
    private val prefetched = java.util.Collections.synchronizedSet(HashSet<String>())

    @JvmStatic fun isPreview(id: String?): Boolean = id != null && id.startsWith(PREFIX)
    private fun key(id: String): Long? = id.removePrefix(PREFIX).toLongOrNull()

    /** Registers a Deezer song and returns it as a Child to queue like any other. */
    fun register(deezerId: Long, title: String, artist: String, album: String, duration: Int, cover: String?): Child {
        val old = map[deezerId]
        map[deezerId] = P(deezerId, title, artist, album, duration, cover, old?.videoId, System.currentTimeMillis())
        persist()
        return child(PREFIX + deezerId)!!
    }

    @JvmStatic
    fun child(id: String): Child? {
        val p = key(id)?.let { map[it] } ?: return null
        return Child(id).apply {
            title = p.title; artist = p.artist; album = p.album; duration = p.duration.takeIf { it > 0 }
            coverArtId = p.cover; isVideo = false
        }
    }

    @JvmStatic fun uri(id: String): Uri = Uri.Builder().scheme(SCHEME).authority(id.removePrefix(PREFIX)).build()

    /** From dzyt://id to the real stream (blocking, on the player thread). */
    fun resolve(uri: Uri, fresh: Boolean, itag: Int): YouTubeMusic.Audio? = audioFor(uri.authority ?: "", fresh, itag = itag)

    /** Stream for a Deezer id ("123", without the prefix); [preferAac] for speakers. Blocking. */
    fun audioFor(deezerId: String, fresh: Boolean = false, preferAac: Boolean = false, itag: Int = 0): YouTubeMusic.Audio? {
        val p = deezerId.toLongOrNull()?.let { map[it] } ?: return null
        return YouTubeMusic.audioOf({
            p.videoId?.takeIf { !YouTubeMusic.isUnavailable(it) }
                ?: YouTubeMusic.find(p.title, p.artist, p.duration)?.also { p.videoId = it; persist() }
        }, fresh, preferAac, itag)
    }

    /** Looks up the next songs' streams in the background, so a skip plays at once. */
    fun prefetchNext(player: androidx.media3.common.Player, count: Int = 2) {
        val start = player.currentMediaItemIndex
        if (start < 0) return
        val ids = (start until minOf(start + 1 + count, player.mediaItemCount))
            .map { player.getMediaItemAt(it).mediaId }.filter { isPreview(it) && prefetched.add(it) }
        if (prefetched.size > 200) prefetched.clear()
        ids.forEach { id -> io.execute {
            if (runCatching { YouTubeMusic.working { fresh -> audioFor(id.removePrefix(PREFIX), fresh) } }.getOrNull() == null) prefetched.remove(id)
        } }
    }

    private fun persist() = io.execute {
        try { file.write(map.values.sortedByDescending { it.at }.take(KEEP)) } catch (e: Exception) { Log.w(TAG, "persist", e) }
    }
}
