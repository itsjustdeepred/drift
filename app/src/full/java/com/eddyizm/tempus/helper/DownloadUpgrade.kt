package com.eddyizm.tempus.helper

import android.content.Context
import android.net.ConnectivityManager
import android.net.Uri
import android.util.Log
import androidx.annotation.OptIn
import androidx.core.content.edit
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.cache.CacheWriter
import com.eddyizm.tempus.App
import com.eddyizm.tempus.model.Download
import com.eddyizm.tempus.repository.DownloadRepository
import com.eddyizm.tempus.service.DownloaderManager
import com.eddyizm.tempus.subsonic.models.Child
import com.eddyizm.tempus.util.DownloadRepair
import com.eddyizm.tempus.util.DownloadUtil
import com.eddyizm.tempus.util.MusicUtil
import com.eddyizm.tempus.util.Preferences
import java.io.IOException
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs

/**
 * Replaces the songs saved on the phone from a YouTube version once the server has them lossless.
 *
 * Undertow adds a song from YouTube at once and may find a better file later: on the server the new file takes
 * its place, while the phone kept the first copy for good. The lossless file is saved as it is, whatever the
 * conversion set for downloads. With that conversion off, the copies it made earlier from a lossless file are
 * replaced too; with it on they are what the user asked for. A file is fetched whole before anything changes, so a pass cut short, or a server
 * that goes away, leaves the copy that was there. Downloads kept in a folder of the user's are not touched.
 */
@OptIn(UnstableApi::class)
object DownloadUpgrade {
    private const val TAG = "DownloadUpgrade"
    private const val PREF_CHECKED = "drift_upgrade_checked_at"
    private const val PREF_LEFTOVERS = "drift_upgrade_leftovers"
    private const val PREF_CONVERTING = "drift_upgrade_checked_converting"
    private const val EVERY_MS = 60 * 60 * 1000L
    /** A queue built before the swap still points at the old bytes, so they stay for a day. */
    private const val KEEP_OLD_MS = 24 * 60 * 60 * 1000L
    private const val MAX_FAILURES = 3
    /** Left free on the phone: lossless files take about three times the space. */
    private const val SPARE_BYTES = 1024L * 1024 * 1024
    private const val MAX_LENGTH_GAP_S = 4

    private val YOUTUBE = setOf("opus", "webm", "m4a")
    private val LOSSLESS = setOf("flac", "wav", "aif", "aiff", "alac", "ape", "wv")

    private val running = AtomicBoolean(false)
    private val prefs get() = App.getInstance().preferences

    /** Call with the app on screen: Android lets the download service start only then. */
    fun checkIfDue(context: Context) {
        val converting = Preferences.preferTranscodedDownload() && Preferences.getAudioTranscodeFormatTranscodedDownload() != "raw"
        val since = System.currentTimeMillis() - prefs.getLong(PREF_CHECKED, 0L)
        // conversion just switched: there may be more to replace, no need to wait
        val recent = since in 0 until EVERY_MS && prefs.getBoolean(PREF_CONVERTING, true) == converting
        if (recent || !onUnmeteredNetwork(context) || !DownloadRepair.isUserAuthenticated()) return
        if (!running.compareAndSet(false, true)) return
        val app = context.applicationContext
        Thread({
            try {
                if (check(app, converting)) prefs.edit {
                    putLong(PREF_CHECKED, System.currentTimeMillis())
                    putBoolean(PREF_CONVERTING, converting)
                }
            } catch (e: Exception) {
                Log.w(TAG, "check failed", e)
            } finally {
                running.set(false)
            }
        }, TAG).start()
    }

    /** False when it stopped halfway and is worth trying again soon. */
    private fun check(context: Context, converting: Boolean): Boolean {
        dropLeftovers(context)
        val generation = DownloaderManager.getRemovalGeneration()
        val candidates = DownloadRepository().allDownloads.filter { (isYouTubeCopy(it) || !converting && isConvertedCopy(it)) && it.downloadUri?.startsWith("http") == true }
        var failures = 0
        for (row in candidates) {
            if (!onUnmeteredNetwork(context) || generation != DownloaderManager.getRemovalGeneration()) return false
            try {
                if (!upgrade(context, row, generation)) return false
                failures = 0
            } catch (e: IOException) {
                Log.w(TAG, "${row.id} left as it is", e)
                if (++failures >= MAX_FAILURES) return false
            }
        }
        return failures == 0
    }

    /** Returns false when Android refused to start the download service. */
    private fun upgrade(context: Context, row: Download, generation: Int): Boolean {
        val current = DownloadRepair.fetchSong(App.getSubsonicClientInstance(false), row.id)
        val better = current?.takeIf { isLossless(it) } ?: (if (isYouTubeCopy(row)) findLossless(row) else null) ?: return true
        if (!hasRoomFor(context, better.size ?: 0L)) {
            Log.w(TAG, "not enough free space, ${row.id} left as it is")
            return true
        }
        val uri = MusicUtil.getDownloadUri(better.id, null).toString() + "&format=raw"
        if (!fetch(context, uri, better.size ?: 0L)) return true

        // the download may have been removed, or made again, while this one was coming in
        if (generation != DownloaderManager.getRemovalGeneration() || DownloadRepository().getDownload(row.id)?.downloadUri != row.downloadUri) {
            DownloadUtil.removeFromDownloadCache(context, uri)
            return true
        }
        // The server still has the YouTube version as a song of its own, maybe in some playlists: its id stays, with
        // the better audio, or those playlists would lose it offline. Its path stays too, it says what is streamed.
        val keepsId = current != null
        val saved = Download(better.takeIf { !keepsId || it.id == row.id } ?: row).apply {
            suffix = better.suffix
            contentType = better.contentType
            bitrate = better.bitrate
            samplingRate = better.samplingRate
            bitDepth = better.bitDepth
            size = better.size
            duration = better.duration
            playlistId = row.playlistId
            playlistName = row.playlistName
            downloadUri = uri
            downloadState = 1
        }
        val tracker = DownloadUtil.getDownloadTracker(context)
        if (!tracker.replace(saved)) return false
        if (saved.id == row.id) row.downloadUri?.let { leaveForLater(it) } else tracker.remove(row.id)
        Log.i(TAG, "${row.id} replaced with ${better.suffix} of ${better.id}")
        return true
    }

    /** The same recording under another id: an album that arrived after the single song. */
    private fun findLossless(row: Download): Child? {
        val title = row.title ?: return null
        val response = App.getSubsonicClientInstance(false).searchingClient
            .search3("$title ${row.artist.orEmpty()}".trim(), 20, 0, 0, 0, 0, 0).execute()
        if (!response.isSuccessful) throw IOException("search3 returned HTTP ${response.code()}")
        return response.body()?.subsonicResponse?.searchResult3?.songs.orEmpty().firstOrNull { isLossless(it) && sameRecording(row, it) }
    }

    /** Saves the whole file next to the other downloads. False when what came is not the file announced. */
    private fun fetch(context: Context, uri: String, size: Long): Boolean {
        val source = DownloadUtil.getDownloadCacheWriterFactory(context).createDataSource()
        CacheWriter(source, DataSpec(Uri.parse(uri)), null, null).cache()
        val saved = DownloadUtil.getDownloadCacheBytes(context, uri)
        if (size > 0 && saved == size) return true
        Log.w(TAG, "got $saved bytes, the server says $size")
        DownloadUtil.removeFromDownloadCache(context, uri)
        return false
    }

    private fun leaveForLater(uri: String) = prefs.edit {
        putStringSet(PREF_LEFTOVERS, prefs.getStringSet(PREF_LEFTOVERS, emptySet()).orEmpty() + "${System.currentTimeMillis()}|$uri")
    }

    private fun dropLeftovers(context: Context) {
        val all = prefs.getStringSet(PREF_LEFTOVERS, emptySet()).orEmpty()
        val (old, recent) = all.partition { System.currentTimeMillis() - (it.substringBefore('|').toLongOrNull() ?: 0L) > KEEP_OLD_MS }
        if (old.isEmpty()) return
        val used = DownloadRepository().allDownloads.mapNotNull { it.downloadUri }.toSet()
        old.map { it.substringAfter('|') }.filter { it !in used }.forEach { DownloadUtil.removeFromDownloadCache(context, it) }
        prefs.edit { putStringSet(PREF_LEFTOVERS, recent.toSet()) }
    }

    private fun hasRoomFor(context: Context, size: Long): Boolean =
        DownloadUtil.getDownloadFreeSpace(context) - size > SPARE_BYTES

    private fun onUnmeteredNetwork(context: Context): Boolean {
        val manager = context.getSystemService(ConnectivityManager::class.java) ?: return false
        return manager.activeNetwork != null && !manager.isActiveNetworkMetered
    }

    private fun extension(path: String?): String = path.orEmpty().substringAfterLast('/').substringAfterLast('.', "").lowercase()

    /** Saved from a file in one of YouTube's formats, converted or not, and not replaced yet. */
    internal fun isYouTubeCopy(row: Child): Boolean =
        extension(row.path).ifEmpty { row.suffix.orEmpty().lowercase() } in YOUTUBE && row.suffix.orEmpty().lowercase() !in LOSSLESS

    /** Saved from a lossless file through the conversion set for downloads. */
    internal fun isConvertedCopy(row: Child): Boolean =
        extension(row.path) in LOSSLESS && row.suffix.orEmpty().lowercase().let { it.isNotEmpty() && it !in LOSSLESS }

    internal fun isLossless(song: Child): Boolean = song.suffix.orEmpty().lowercase() in LOSSLESS

    internal fun sameRecording(a: Child, b: Child): Boolean {
        val titleA = a.title ?: return false
        val titleB = b.title ?: return false
        if (TextMatch.norm(titleA) != TextMatch.norm(titleB) || TextMatch.variant(titleA) != TextMatch.variant(titleB)) return false
        if (TextMatch.artists(a.artist.orEmpty()).intersect(TextMatch.artists(b.artist.orEmpty()).toSet()).isEmpty()) return false
        return abs((a.duration ?: return false) - (b.duration ?: return false)) <= MAX_LENGTH_GAP_S
    }
}
