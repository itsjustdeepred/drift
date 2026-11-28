package com.eddyizm.tempus.helper

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/**
 * Drift: "Recognize song". Recognition runs on the phone ([com.eddyizm.tempus.recognition.SongRecognizer]); [resolve] then
 * looks the song up in the library (song id) and on Deezer (id Undertow can download).
 */
object DriftRecognition {

    data class Song(
        val title: String, val artist: String, val album: String?, val cover: String?,
        val isrc: String?, val songId: String?, val deezerId: Long?,
    )

    sealed class Result {
        data class Found(val song: Song) : Result()
        object NotFound : Result()
        data class Failed(val message: String) : Result()
    }

    private val http = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS).writeTimeout(30, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS).build()

    private fun JsonObject.str(k: String): String? = get(k)?.takeIf { !it.isJsonNull }?.asString?.takeIf { it.isNotBlank() }

    /** Library id and Deezer id for a song recognized on the phone. Call off the main thread. */
    @JvmStatic
    fun resolve(s: com.eddyizm.tempus.recognition.SongRecognizer.Song): Song {
        val norm = com.eddyizm.tempus.helper.TextMatch::norm
        val title = norm(s.title)
        val artistWords = norm(s.artist).split(' ').filter { it.length > 1 }.toSet()
        fun sameArtist(a: String?) = a != null && norm(a).split(' ').any { it in artistWords }
        val songId = runCatching {
            com.eddyizm.tempus.App.getSubsonicClientInstance(false).searchingClient.search3(s.title, 20, 0, 0, 0, 0, 0)
                .execute().body()?.subsonicResponse?.searchResult3?.songs
                ?.firstOrNull { norm(it.title ?: "") == title && sameArtist(it.artist) }?.id
        }.getOrNull()
        val deezerId = runCatching {
            val q = okhttp3.HttpUrl.Builder().scheme("https").host("api.deezer.com").addPathSegments("search/track")
                .addQueryParameter("q", "artist:\"${s.artist}\" track:\"${s.title}\"").addQueryParameter("limit", "5").build()
            http.newCall(okhttp3.Request.Builder().url(q).build()).execute().use { r ->
                JsonParser.parseString(r.body.string()).asJsonObject.getAsJsonArray("data")?.map { it.asJsonObject }
                    ?.firstOrNull { norm(it.str("title") ?: "") == title }?.get("id")?.asLong
            }
        }.getOrNull()
        return Song(s.title, s.artist, s.album, s.cover, s.isrc, songId, deezerId)
    }
}
