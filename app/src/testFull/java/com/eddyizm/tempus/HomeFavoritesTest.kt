package com.eddyizm.tempus

import com.eddyizm.tempus.helper.HomeFavorites
import com.eddyizm.tempus.subsonic.models.AlbumID3
import com.eddyizm.tempus.subsonic.models.Child
import com.eddyizm.tempus.subsonic.models.Playlist
import com.eddyizm.tempus.ui.fragment.LibraryOrder
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HomeFavoritesTest {
    private fun album(id: String) = AlbumID3(id = id, name = "Album $id", artist = "Alice", coverArtId = "c$id")
    private fun playlist(id: String) = Playlist(id).apply { name = "List $id" }
    private fun song(id: String, albumId: String?) = Child(id).apply { this.albumId = albumId; album = "One"; artist = "Bob" }

    private val recent = (1..10).map { album("$it") }
    private val playlists = (1..4).map { playlist("$it") }

    @Test
    fun favoritesComeFirstAndSuggestionsFillThePanel() {
        val tiles = HomeFavorites.panel(setOf("3"), listOf(album("2")), recent, playlists, emptySet())
        assertEquals(listOf("p:3", "a:2", "p:1", "p:2", "a:1", "a:3", "a:4", "a:5"), tiles.map { it.key })
        assertEquals(listOf(true, true, false), tiles.take(3).map { it.favorite })
    }

    @Test
    fun everyFavoriteIsShownHoweverMany() {
        val tiles = HomeFavorites.panel(emptySet(), recent, recent, playlists, emptySet())
        assertEquals(10, tiles.size)
        assertTrue(tiles.all { it.favorite })
    }

    @Test
    fun suggestionsCanBeTurnedOff() {
        val tiles = HomeFavorites.panel(setOf("3"), listOf(album("2")), recent, playlists, emptySet(), suggest = false)
        assertEquals(listOf("p:3", "a:2"), tiles.map { it.key })
    }

    @Test
    fun whatWasRemovedIsNotSuggestedAgain() {
        val tiles = HomeFavorites.panel(emptySet(), emptyList(), recent, playlists, setOf("p:1", "a:1"))
        assertEquals(listOf("p:2", "p:3", "a:2"), tiles.take(3).map { it.key })
        assertEquals(HomeFavorites.PANEL_SIZE, tiles.size)
    }

    @Test
    fun theOrderMadeByHandWinsAndNewPlaylistsGoOnTop() {
        fun ids(favorites: Set<String>, order: List<String>) = LibraryOrder.sort(playlists, favorites, order).map { it.id }
        assertEquals(listOf("4", "3", "1", "2"), ids(setOf("2"), listOf("3", "1", "2")))
        assertEquals("2", ids(setOf("2"), emptyList()).first())
    }

    @Test
    fun albumsSurviveBeingSaved() {
        val back = HomeFavorites.decode(HomeFavorites.encode(listOf(album("1"), album("2"))))
        assertEquals(listOf("1" to "Album 1", "2" to "Album 2"), back.map { it.id to it.name })
        assertEquals("c1", back[0].coverArtId)
        assertTrue(HomeFavorites.decode(null).isEmpty())
        assertTrue(HomeFavorites.decode("not json").isEmpty())
    }

    @Test
    fun downloadedSongsOfOneAlbumGiveThatAlbum() {
        assertEquals("9", HomeFavorites.albumOf(listOf(song("a", "9"), song("b", "9")))?.id)
        assertNull(HomeFavorites.albumOf(listOf(song("a", "9"), song("b", "8"))))
        assertNull(HomeFavorites.albumOf(listOf(song("a", null))))
    }
}
