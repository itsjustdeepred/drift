package com.eddyizm.tempus.helper

import android.util.Log
import com.eddyizm.tempus.App
import com.eddyizm.tempus.helper.DriftSpotify.Bulk
import com.eddyizm.tempus.helper.DriftSpotify.Entry
import com.eddyizm.tempus.helper.DriftSpotify.Followed
import com.eddyizm.tempus.helper.DriftSpotify.G_FOLLOWED
import com.eddyizm.tempus.helper.DriftSpotify.ItemState
import com.eddyizm.tempus.helper.DriftSpotify.PREFIX
import com.eddyizm.tempus.helper.DriftSpotify.Playlist
import com.eddyizm.tempus.helper.DriftSpotify.Track
import com.eddyizm.tempus.subsonic.models.Child
import com.eddyizm.tempus.util.Preferences
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Drift: charts and editorial playlists from Undertow, which reads each playlist and reports which songs are
 * already in the library (Navidrome ids); missing ones are downloaded on request.
 */
object UndertowCatalog : DriftSpotify.Source {
    private const val TAG = "UndertowCatalog"
    // saved under another language or an earlier name ("Drift · " is reserved for Undertow's mixes, matched only to update)
    private val OLD_PREFIXES get() = DriftSpotify.ALL_PREFIXES - PREFIX
    private val http = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(90, TimeUnit.SECONDS).build()
    override val enabled get() = Undertow.enabled
    private fun req(path: String) = Undertow.req(path)
    /** Country of the phone (network/SIM, then system region): picks the local charts. */
    private fun country() = DriftCountry.get()
    private fun str(o: JsonObject, k: String) = o[k]?.takeIf { !it.isJsonNull }?.asString
    private fun enc(id: String) = java.net.URLEncoder.encode(id, "UTF-8")

    override fun catalog(): List<Entry>? = if (!enabled) null else try {
        http.newCall(req("/playlists?country=" + country()).build()).execute().use { r ->
            if (!r.isSuccessful) return null
            JsonParser.parseString(r.body.string()).asJsonArray.map { it.asJsonObject }.map {
                Entry(it["id"].asString, it["group"].asString, it["name"].asString,
                    str(it, "cover"), it["count"].asInt, str(it, "provider").orEmpty(), it["followed"]?.asBoolean ?: false,
                    groupTitle = str(it, "group_title"))
            }
        }
    } catch (e: Exception) { Log.w(TAG, "catalog", e); null }

    override fun playlist(id: String): Playlist? = try {
        http.newCall(req("/playlists/${enc(id)}").build()).execute().use { r ->
            if (!r.isSuccessful) return null
            val o = JsonParser.parseString(r.body.string()).asJsonObject
            Playlist(o["id"].asString, o["name"].asString, str(o, "cover"), o.getAsJsonArray("tracks").map { it.asJsonObject }.map {
                Track(it["title"].asString, it["artist"].asString, it["duration"].asInt, str(it, "song_id"))
            }, o["followed"]?.asBoolean ?: false, o["auto_download"]?.asBoolean ?: false)
        }
    } catch (e: Exception) { Log.w(TAG, "playlist", e); null }

    override fun add(url: String): String? = try {
        val body = JsonObject().apply { addProperty("url", url) }.toString().toRequestBody("application/json".toMediaType())
        http.newCall(req("/playlists").post(body).build()).execute().use { r ->
            if (!r.isSuccessful) null else JsonParser.parseString(r.body.string()).asJsonObject["id"].asString
        }
    } catch (e: Exception) { Log.w(TAG, "add", e); null }

    private fun bulk(r: okhttp3.Response): Bulk? {
        if (!r.isSuccessful) return null
        val o = JsonParser.parseString(r.body.string()).asJsonObject
        val items = o.getAsJsonArray("tracks")?.associate { e ->
            val t = e.asJsonObject
            t["index"].asInt to ItemState(t["state"].asString, t["progress"].asFloat)
        }.orEmpty()
        return Bulk(o["running"].asBoolean, o["total"].asInt, o["done"].asInt, o["queued"].asInt, o["not_found"].asInt,
            o["active"]?.asBoolean ?: o["running"].asBoolean, o["progress"]?.asFloat ?: 0f,
            o["downloaded"]?.asInt ?: 0, o["failed"]?.asInt ?: 0, items)
    }

    override fun downloadMissing(id: String): Bulk? = try {
        http.newCall(req("/playlists/${enc(id)}/download").post("".toRequestBody(null)).build()).execute().use { bulk(it) }
    } catch (e: Exception) { Log.w(TAG, "download", e); null }

    override fun downloadState(id: String): Bulk? = try {
        http.newCall(req("/playlists/${enc(id)}/download").build()).execute().use { bulk(it) }
    } catch (e: Exception) { Log.w(TAG, "state", e); null }

    override fun follow(id: String, autoDownload: Boolean): Boolean = try {
        val body = JsonObject().apply { addProperty("auto_download", autoDownload) }.toString().toRequestBody("application/json".toMediaType())
        http.newCall(req("/playlists/${enc(id)}/follow").post(body).build()).execute().use { it.isSuccessful }
    } catch (e: Exception) { Log.w(TAG, "follow", e); false }

    override fun unfollow(id: String): Boolean = try {
        http.newCall(req("/playlists/${enc(id)}/follow").delete().build()).execute().use { it.isSuccessful }
    } catch (e: Exception) { Log.w(TAG, "unfollow", e); false }

    override fun followed(): List<Followed>? = try {
        http.newCall(req("/follows").build()).execute().use { r ->
            if (!r.isSuccessful) null else JsonParser.parseString(r.body.string()).asJsonArray.map { it.asJsonObject }.map {
                val sync = it["last_sync"]?.takeIf { v -> !v.isJsonNull }?.let { v -> runCatching { v.asDouble.toLong() }.getOrNull()
                    ?: runCatching { java.time.OffsetDateTime.parse(v.asString).toEpochSecond() }.getOrNull() } ?: 0L
                Followed(
                    Entry(it["id"].asString, G_FOLLOWED, str(it, "name") ?: "", str(it, "cover"), it["count"]?.asInt ?: 0,
                        str(it, "provider").orEmpty(), true),
                    it["in_library"]?.asInt ?: 0, sync, it["last_new_tracks"]?.asInt ?: 0)
            }
        }
    } catch (e: Exception) { Log.w(TAG, "followed", e); null }

    override fun follows(): List<String>? = try {
        http.newCall(req("/follows").build()).execute().use { r ->
            if (!r.isSuccessful) null else JsonParser.parseString(r.body.string()).asJsonArray.map { it.asJsonObject["id"].asString }
        }
    } catch (e: Exception) { Log.w(TAG, "follows", e); null }

    override fun syncSaved(): Int {
        val ids = follows() ?: throw java.io.IOException("Undertow does not answer")
        val client = App.getSubsonicClientInstance(false).playlistClient
        val mine = ServerPlaylists.of(client.playlists.execute()).map { it.name }.toSet()
        var n = 0
        for (id in ids) {
            val p = playlist(id) ?: continue
            if (PREFIX + p.name in mine || OLD_PREFIXES.any { it + p.name in mine }) { if (save(p)) n++ }
        }
        return n
    }

    override fun downloadFollowed(context: android.content.Context, only: String?): Int {
        val ids = only?.let { listOf(it) } ?: follows() ?: return 0
        var total = 0
        for (id in ids) {
            val p = playlist(id) ?: continue
            val songs = songs(p.tracks.mapNotNull { it.songId }.distinct())
            if (songs.isEmpty()) continue
            total += songs.size
            android.os.Handler(android.os.Looper.getMainLooper()).post {
                com.eddyizm.tempus.util.DownloadUtil.downloadMissing(context, songs, "undertow:$id", PREFIX + p.name) { }
            }
        }
        return total
    }

    private val pool = Executors.newFixedThreadPool(6)

    /** Library songs for the given ids, in the same order (getSong in parallel). */
    override fun songs(ids: List<String>): List<Child> {
        val client = App.getSubsonicClientInstance(false).browsingClient
        return ids.map { id -> pool.submit<Child?> {
            runCatching { client.getSong(id).execute().body()?.subsonicResponse?.song }.getOrNull()
        } }.mapNotNull { runCatching { it.get(20, TimeUnit.SECONDS) }.getOrNull() }
    }

    override fun save(p: Playlist): Boolean = try {
        val client = App.getSubsonicClientInstance(false).playlistClient
        val name = PREFIX + p.name
        val me = Preferences.getUser()
        val current = ServerPlaylists.of(client.playlists.execute())
            .firstOrNull { (it.name == name || OLD_PREFIXES.any { o -> it.name == o + p.name }) && (it.owner == null || it.owner.equals(me, true)) }
        val ids = ArrayList(p.tracks.mapNotNull { it.songId }.distinct())
        // no song matched: an empty list would wipe the saved playlist
        ids.isNotEmpty() && ServerPlaylists.ok(client.createPlaylist(current?.id, if (current == null) name else null, ids).execute())
    } catch (e: Exception) { Log.w(TAG, "save", e); false }
}
