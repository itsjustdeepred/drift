package com.eddyizm.tempus.helper

import android.view.View
import android.widget.TextView
import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import com.eddyizm.tempus.App
import com.eddyizm.tempus.R
import com.eddyizm.tempus.subsonic.models.AlbumID3
import com.eddyizm.tempus.subsonic.models.Child
import com.eddyizm.tempus.subsonic.models.Playlist
import com.eddyizm.tempus.util.Preferences
import com.google.gson.Gson

/** One tile of the Home panel. */
sealed class HomeTile {
    abstract val key: String
    abstract val favorite: Boolean

    data class A(val album: AlbumID3, override val favorite: Boolean) : HomeTile() {
        override val key get() = "a:${album.id}"
    }

    data class P(val playlist: Playlist, override val favorite: Boolean) : HomeTile() {
        override val key get() = "p:${playlist.id}"
    }
}

/**
 * The albums kept in the favorites of the Home, in the order they were added, and the suggestions removed from it.
 * Both stay on the phone, one list per server. Favorite playlists are the pinned ones of the database.
 */
object HomeFavorites {
    /** With fewer favorites than this, the panel is completed with recent albums and playlists. */
    const val PANEL_SIZE = 8

    private val gson = Gson()
    private val prefs get() = App.getInstance().preferences
    private fun key(name: String) = "drift_home_${name}_${Preferences.getServerId().orEmpty()}"

    private val albumsLive = MutableLiveData<List<AlbumID3>>(emptyList())
    private val hiddenLive = MutableLiveData<Set<String>>(emptySet())
    val albums: LiveData<List<AlbumID3>> get() = albumsLive
    val hidden: LiveData<Set<String>> get() = hiddenLive

    /** Reads the lists of the server in use. Main thread, as every function here that changes them. */
    fun refresh() {
        albumsLive.value = read()
        hiddenLive.value = readHidden()
    }

    private fun read(): List<AlbumID3> = decode(prefs.getString(key("albums"), null))
    private fun readHidden(): Set<String> = prefs.getStringSet(key("hidden"), emptySet()).orEmpty().toSet()

    internal fun encode(albums: List<AlbumID3>): String = gson.toJson(albums.map { it.strippedForNav() }.toTypedArray())
    internal fun decode(json: String?): List<AlbumID3> =
        runCatching { gson.fromJson(json, Array<AlbumID3?>::class.java) }.getOrNull().orEmpty().filterNotNull().filter { !it.id.isNullOrEmpty() }

    @JvmStatic fun contains(albumId: String?): Boolean = read().any { it.id == albumId }

    @JvmStatic fun label(albumId: String?): Int = if (contains(albumId)) R.string.drift_fav_remove else R.string.drift_fav_add

    @JvmStatic fun icon(albumId: String?): Int = if (contains(albumId)) R.drawable.ic_favorite else R.drawable.ic_favorites_outlined

    @JvmStatic
    fun toggle(album: AlbumID3) {
        val id = album.id?.takeIf { it.isNotEmpty() } ?: return
        val now = read()
        val adding = now.none { it.id == id }
        prefs.edit().putString(key("albums"), encode(if (adding) now + album else now.filter { it.id != id })).apply()
        if (adding) setHidden("a:$id", false)
        refresh()
    }

    /** A tile removed from the Home is not suggested again, until it is added to the favorites. */
    fun setHidden(tile: String, hide: Boolean) {
        val now = readHidden()
        prefs.edit().putStringSet(key("hidden"), if (hide) now + tile else now - tile).apply()
        refresh()
    }

    fun restoreHidden() {
        prefs.edit().remove(key("hidden")).apply()
        refresh()
    }

    /** Settings: the free places of the panel can stay empty. */
    val suggest: Boolean get() = prefs.getBoolean("drift_home_suggest", true)

    /** The album a group of downloaded songs belongs to, null when they are not all of the same one. */
    @JvmStatic
    fun albumOf(songs: List<Child>): AlbumID3? {
        val first = songs.firstOrNull() ?: return null
        val id = first.albumId?.takeIf { it.isNotEmpty() } ?: return null
        if (songs.any { it.albumId != id }) return null
        return AlbumID3(id = id, name = first.album, artist = first.albumArtist?.takeIf { it.isNotBlank() } ?: first.artist, coverArtId = first.coverArtId)
    }

    /** The "Home favorites" row of a menu; it stays hidden without an album. */
    @JvmStatic
    fun bindRow(row: TextView, album: AlbumID3?, done: Runnable) {
        val id = album?.id
        if (id.isNullOrEmpty()) return
        row.visibility = View.VISIBLE
        row.setText(label(id))
        row.setCompoundDrawablesRelativeWithIntrinsicBounds(icon(id), 0, 0, 0)
        row.setOnClickListener { toggle(album); done.run() }
    }

    /** Every favorite first, however many; then two playlists, recent albums and the other playlists as suggestions. */
    fun panel(pinned: Set<String>, albums: List<AlbumID3>, recent: List<AlbumID3>, playlists: List<Playlist>, hidden: Set<String>, suggest: Boolean = true): List<HomeTile> {
        val (mine, rest) = playlists.partition { it.id in pinned }
        val others = rest.filter { "p:${it.id}" !in hidden }
        val favorites = mine.map { HomeTile.P(it, true) } + albums.map { HomeTile.A(it, true) }
        if (!suggest) return favorites
        val suggested = others.take(2).map { HomeTile.P(it, false) } + recent.map { HomeTile.A(it, false) } + others.drop(2).map { HomeTile.P(it, false) }
        val taken = favorites.map { it.key }.toSet()
        return favorites + suggested.filter { it.key !in taken && it.key !in hidden }.distinctBy { it.key }.take((PANEL_SIZE - favorites.size).coerceAtLeast(0))
    }
}
